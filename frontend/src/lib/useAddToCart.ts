"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "./api";
import { useAuth } from "./auth";
import { useCart } from "./cart";
import { errMsg } from "./format";
import { useToast } from "@/components/ui";

export function useAddToCart() {
  const { user } = useAuth();
  const { setCart } = useCart();
  const toast = useToast();
  const router = useRouter();
  const [busy, setBusy] = useState<number | null>(null);

  async function add(productId: number, qty = 1, name?: string) {
    if (!user) {
      toast("Please log in to add items to your cart", "info");
      router.push("/login");
      return;
    }
    if (user.role !== "customer") {
      toast("Only customer accounts can shop. Log in as a customer.", "error");
      return;
    }
    setBusy(productId);
    try {
      setCart(await api.addToCart(productId, qty));
      toast(`${name ?? "Item"} added to cart`, "success");
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setBusy(null);
    }
  }
  return { add, busy };
}
