"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, CartOut } from "./api";
import { useAuth } from "./auth";
import { errMsg } from "./format";

interface CartState {
  cart: CartOut | null;
  count: number;
  /** Set when the cart could not be loaded, so pages can show an error instead of spinning forever. */
  error: string | null;
  setCart: (c: CartOut | null) => void;
  refresh: () => Promise<void>;
}
const Ctx = createContext<CartState | null>(null);

export function CartProvider({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  const [cart, setCartState] = useState<CartOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const setCart = useCallback((c: CartOut | null) => {
    setCartState(c);
    if (c) setError(null);
  }, []);

  const refresh = useCallback(async () => {
    if (!user || user.role !== "customer") {
      setCartState(null);
      return;
    }
    try {
      setCartState(await api.cart());
      setError(null);
    } catch (e) {
      setError(errMsg(e));
    }
  }, [user]);

  const isCustomer = ready && user?.role === "customer";
  useEffect(() => {
    if (!isCustomer) return;
    let cancelled = false;
    api
      .cart()
      .then((c) => {
        if (cancelled) return;
        setCartState(c);
        setError(null);
      })
      .catch((e) => !cancelled && setError(errMsg(e)));
    return () => {
      cancelled = true;
    };
  }, [isCustomer, user?.id]);

  const visible = isCustomer ? cart : null;
  const value = useMemo(
    () => ({ cart: visible, count: visible?.item_count ?? 0, error: isCustomer ? error : null, setCart, refresh }),
    [visible, isCustomer, error, setCart, refresh],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCart(): CartState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCart must be used inside CartProvider");
  return v;
}
