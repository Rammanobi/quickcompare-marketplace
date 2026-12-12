"use client";

import { FieldError } from "@/lib/api";

/** Maps a 422 `details` list ([{field,message}]) to a field->message record. */
export function fieldErrors(details: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (Array.isArray(details)) {
    for (const d of details as FieldError[]) {
      if (d && typeof d.field === "string") out[d.field.split(".").pop() as string] = d.message;
    }
  }
  return out;
}
