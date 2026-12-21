import { useEffect, useRef, useState } from "react";
import { Camera, Trash2 } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";

interface UserAvatarProps {
  name?: string | null;
  imageUrl?: string | null;
  size?: "xs" | "sm" | "md" | "lg" | "xl";
  className?: string;
}

const SIZE_CLASSES: Record<NonNullable<UserAvatarProps["size"]>, string> = {
  xs: "h-6 w-6 text-[10px]",
  sm: "h-8 w-8 text-xs",
  md: "h-10 w-10 text-sm",
  lg: "h-12 w-12 text-base",
  xl: "h-16 w-16 text-lg",
};

function getInitials(name?: string | null): string {
  const clean = (name || "").trim();
  if (!clean) return "U";
  const parts = clean.split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

export function UserAvatar({ name, imageUrl, size = "md", className = "" }: UserAvatarProps) {
  const [imgError, setImgError] = useState(false);

  useEffect(() => {
    setImgError(false);
  }, [imageUrl]);

  const sizeCls = SIZE_CLASSES[size];
  const resolvedSrc = imageUrl && !imgError ? imageUrl : null;

  if (resolvedSrc) {
    return (
      <img
        src={resolvedSrc}
        alt={name ? `${name} profile image` : "User profile image"}
        onError={() => setImgError(true)}
        className={`${sizeCls} rounded-full object-cover border border-slate-200 bg-slate-100 shrink-0 ${className}`}
      />
    );
  }

  return (
    <div
      aria-label={name ? `${name} avatar` : "User avatar"}
      className={`${sizeCls} rounded-full bg-navy-900 text-white font-semibold flex items-center justify-center border border-slate-700/30 shrink-0 select-none ${className}`}
    >
      {getInitials(name)}
    </div>
  );
}

interface ProfileImageControlsProps {
  userId: string;
  userName?: string;
  hasImage?: boolean;
  compact?: boolean;
  onUpdated: () => Promise<void> | void;
  onNotify: (msg: string, type: "success" | "error" | "info") => void;
}

export function ProfileImageControls({
  userId,
  userName,
  hasImage,
  compact = false,
  onUpdated,
  onNotify,
}: ProfileImageControlsProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      onNotify("Profile image must be 2 MB or smaller.", "error");
      return;
    }
    const formData = new FormData();
    formData.append("file", file);
    setBusy(true);
    try {
      await api.post(`/users/${userId}/profile-image`, formData);
      await onUpdated();
      onNotify(`Profile image updated${userName ? ` for ${userName}` : ""}`, "success");
    } catch (err) {
      onNotify(getErrorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async () => {
    setBusy(true);
    try {
      await api.delete(`/users/${userId}/profile-image`);
      await onUpdated();
      onNotify(`Profile image removed${userName ? ` for ${userName}` : ""}`, "info");
    } catch (err) {
      onNotify(getErrorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="inline-flex items-center gap-1.5">
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={handleFileChange}
      />
      <button
        type="button"
        disabled={busy}
        onClick={() => inputRef.current?.click()}
        className={`inline-flex items-center gap-1 rounded border border-slate-300 bg-white font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 transition-colors ${
          compact ? "px-2 py-1 text-[11px]" : "px-2.5 py-1.5 text-xs"
        }`}
        title="Upload PNG, JPEG, or WebP (max 2 MB)"
      >
        <Camera className="h-3.5 w-3.5" />
        <span>{busy ? "Uploading..." : hasImage ? "Change Photo" : "Upload Photo"}</span>
      </button>
      {hasImage && (
        <button
          type="button"
          disabled={busy}
          onClick={handleRemove}
          className={`inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50 transition-colors ${
            compact ? "px-2 py-1 text-[11px]" : "px-2.5 py-1.5 text-xs"
          }`}
          title="Remove profile image"
        >
          <Trash2 className="h-3.5 w-3.5" />
          {!compact && <span>Remove</span>}
        </button>
      )}
    </span>
  );
}
