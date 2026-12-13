import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Document Intelligence",
  description: "Upload, extract, validate and search business documents",
};

const NAV = [
  { href: "/", label: "Documents" },
  { href: "/search", label: "Search" },
  { href: "/cross-verify", label: "Cross-verify" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="border-b border-slate-200 bg-white">
          <nav className="mx-auto flex max-w-7xl items-center gap-8 px-6 py-3">
            <Link href="/" className="text-lg font-semibold text-indigo-700">
              DocIntel
            </Link>
            {NAV.map((item) => (
              <Link key={item.href} href={item.href} className="text-sm text-slate-600 hover:text-indigo-700">
                {item.label}
              </Link>
            ))}
          </nav>
        </header>
        <main className="mx-auto max-w-7xl px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
