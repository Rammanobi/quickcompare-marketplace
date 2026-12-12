import type { Metadata } from "next";
import { Schibsted_Grotesk } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { CartProvider } from "@/lib/cart";
import { ToastProvider } from "@/components/ui";
import { Header } from "@/components/Header";

const font = Schibsted_Grotesk({ variable: "--font-sans-app", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "QuickCompare — compare quick-commerce grocery prices",
  description: "Compare grocery prices across Blinkit, Zepto and Instamart, and shop from local vendors.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${font.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <ToastProvider>
          <AuthProvider>
            <CartProvider>
              <Header />
              <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
              <footer className="border-t border-gray-200 py-4 text-center text-xs text-gray-500">
                QuickCompare · take-home demo · payments are mock (test mode)
              </footer>
            </CartProvider>
          </AuthProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
