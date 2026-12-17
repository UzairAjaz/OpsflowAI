"""Deploy the CloudWatch Logs -> Lambda -> SQS forwarder.

Usage:
    python -m scripts.deploy_cloudwatch_lambda --profile opsflow-prod

The script is idempotent: it creates or updates the Lambda execution role,
function, invoke permission, and CloudWatch subscription filter.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import time
import zipfile

import boto3
from botocore.exceptions import ClientError

ACCOUNT_ID = "213005831071"
REGION = "ap-southeast-2"
FUNCTION_NAME = "opsflow-cloudwatch-forwarder"
ROLE_NAME = "opsflow-lambda-forwarder"
ROLE_POLICY_NAME = "opsflow-cloudwatch-forwarder"
LOG_GROUP = "/opsflow/retriva-api"
QUEUE_URL = f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT_ID}/opsflow-alerts"
HANDLER_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "lambda"
    / "cloudwatch_forwarder"
    / "handler.py"
)
TRACE_CONTEXT_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "observability"
    / "trace_context.py"
)
BUILD_DIR = pathlib.Path(__file__).resolve().parents[1] / "build"
ZIP_PATH = BUILD_DIR / "opsflow-cloudwatch-forwarder.zip"

TRUST_POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole",
        }
    ],
}

ROLE_POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:PutLogEvents",
            ],
            "Resource": (
                f"arn:aws:logs:{REGION}:{ACCOUNT_ID}:"
                f"log-group:/aws/lambda/{FUNCTION_NAME}:*"
            ),
        },
        {
            "Effect": "Allow",
            "Action": "sqs:SendMessage",
            "Resource": f"arn:aws:sqs:{REGION}:{ACCOUNT_ID}:opsflow-alerts",
        },
    ],
}


def _wait_for_function(lambda_client, function_name: str) -> dict:
    for _ in range(60):
        try:
            config = lambda_client.get_function(FunctionName=function_name)[
                "Configuration"
            ]
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
            time.sleep(2)
            continue
        if config.get("State") == "Active" and config.get("LastUpdateStatus") in (
            None,
            "Successful",
        ):
            return config
        time.sleep(2)
    raise RuntimeError("Lambda did not become active in time")


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy the OpsFlow CloudWatch forwarder")
    parser.add_argument("--profile", default="opsflow-prod")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    identity = session.client("sts").get_caller_identity()
    if identity["Account"] != ACCOUNT_ID:
        raise SystemExit(
            f"Wrong AWS account: {identity['Account']} (expected {ACCOUNT_ID})"
        )

    iam = session.client("iam")
    try:
        iam.create_role(
            RoleName=ROLE_NAME,
            AssumeRolePolicyDocument=json.dumps(TRUST_POLICY),
            Description="CloudWatch Logs forwarder for OpsFlow",
        )
        print(f"created role {ROLE_NAME}")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        print(f"role {ROLE_NAME} already exists")

    iam.put_role_policy(
        RoleName=ROLE_NAME,
        PolicyName=ROLE_POLICY_NAME,
        PolicyDocument=json.dumps(ROLE_POLICY),
    )
    role_arn = iam.get_role(RoleName=ROLE_NAME)["Role"]["Arn"]
    print(f"role policy applied: {role_arn}")

    BUILD_DIR.mkdir(exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(HANDLER_PATH, arcname="handler.py")
        archive.write(TRACE_CONTEXT_PATH, arcname="trace_context.py")
    print(f"package: {ZIP_PATH} ({ZIP_PATH.stat().st_size} bytes)")

    environment = {
        "Variables": {
            "ALERT_QUEUE_URL": QUEUE_URL,
            "DEFAULT_TENANT_ID": "retriva",
            "ENVIRONMENT": "staging",
            "SERVICE_NAME": "retriva-api",
            "SERVICE_LOG_GROUP_MAP": json.dumps({LOG_GROUP: "retriva-api"}),
        }
    }

    lambda_client = session.client("lambda")
    try:
        lambda_client.get_function(FunctionName=FUNCTION_NAME)
        exists = True
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        exists = False

    if exists:
        lambda_client.update_function_configuration(
            FunctionName=FUNCTION_NAME,
            Role=role_arn,
            Handler="handler.handler",
            Runtime="python3.12",
            Timeout=30,
            MemorySize=256,
            Environment=environment,
        )
        _wait_for_function(lambda_client, FUNCTION_NAME)
        lambda_client.update_function_code(
            FunctionName=FUNCTION_NAME,
            ZipFile=ZIP_PATH.read_bytes(),
            Publish=True,
        )
        print(f"updated function {FUNCTION_NAME}")
    else:
        lambda_client.create_function(
            FunctionName=FUNCTION_NAME,
            Runtime="python3.12",
            Role=role_arn,
            Handler="handler.handler",
            Code={"ZipFile": ZIP_PATH.read_bytes()},
            Description="CloudWatch Logs to OpsFlow SQS forwarder",
            Timeout=30,
            MemorySize=256,
            Publish=True,
            Environment=environment,
        )
        print(f"created function {FUNCTION_NAME}")

    config = _wait_for_function(lambda_client, FUNCTION_NAME)
    function_arn = config["FunctionArn"]
    print(f"function ready: {function_arn}")

    try:
        lambda_client.add_permission(
            FunctionName=FUNCTION_NAME,
            StatementId="cloudwatch-subscription",
            Action="lambda:InvokeFunction",
            Principal=f"logs.{REGION}.amazonaws.com",
            SourceArn=(
                f"arn:aws:logs:{REGION}:{ACCOUNT_ID}:"
                f"log-group:{LOG_GROUP}:*"
            ),
        )
        print("added CloudWatch invoke permission")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceConflictException":
            raise
        print("CloudWatch invoke permission already exists")

    session.client("logs").put_subscription_filter(
        logGroupName=LOG_GROUP,
        filterName="opsflow-all",
        filterPattern="",
        destinationArn=function_arn,
    )
    print(f"subscription filter opsflow-all -> {function_arn}")
    print(f"queue: {QUEUE_URL}")


if __name__ == "__main__":
    main()
