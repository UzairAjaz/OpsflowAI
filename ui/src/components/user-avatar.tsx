import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

function initialsFor(name: string | null | undefined): string {
  const cleaned = (name ?? "").trim();
  if (!cleaned) return "OP";
  const words = cleaned.split(/\s+/).filter(Boolean);
  if (words.length === 1) {
    return words[0].slice(0, 2).toUpperCase();
  }
  return `${words[0][0]}${words[words.length - 1][0]}`.toUpperCase();
}

const sizeClasses = {
  xs: "h-6 w-6 text-[9px]",
  sm: "h-7 w-7 text-[10px]",
  md: "h-9 w-9 text-[11px]",
  lg: "h-16 w-16 text-lg",
} as const;

export function UserAvatar({
  name,
  avatarUrl,
  size = "sm",
  className,
}: {
  name: string | null | undefined;
  avatarUrl?: string | null;
  size?: keyof typeof sizeClasses;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [avatarUrl]);

  const showImage = Boolean(avatarUrl) && !failed;
  return (
    <span
      className={cn(
        "relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-border/70 bg-surface font-semibold text-foreground",
        sizeClasses[size],
        className,
      )}
      aria-hidden={showImage ? undefined : true}
    >
      {showImage ? (
        <img
          src={avatarUrl ?? ""}
          alt={name ? `${name} avatar` : "User avatar"}
          referrerPolicy="no-referrer"
          loading="lazy"
          onError={() => setFailed(true)}
          className="h-full w-full object-cover"
        />
      ) : (
        <span>{initialsFor(name)}</span>
      )}
    </span>
  );
}
