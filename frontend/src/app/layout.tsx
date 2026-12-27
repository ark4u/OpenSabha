import type { Metadata } from "next";
import Link from "next/link";
import { getMessages } from "@/lib/messages";
import { ReportErrorLink } from "./ReportErrorLink";
import "./globals.css";

const m = getMessages();

export const metadata: Metadata = {
  title: { default: m.site.name, template: `%s · ${m.site.name}` },
  description: m.site.description,
};

// Nothing here may need the request: the "Not found" page is static only while its layout is.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>
        <header className="site-header">
          <Link className="brand" href="/">
            {m.site.name}
          </Link>
          <span className="tagline">{m.site.tagline}</span>
          <nav>
            <Link href="/sessions">{m.nav.sessions}</Link>
            <Link href="/bills">{m.nav.bills}</Link>
            <Link href="/ministries">{m.nav.ministries}</Link>
            <Link className="find" href="/members">
              {m.nav.findYourMp}
            </Link>
          </nav>
        </header>
        <main>{children}</main>
        <footer className="site-footer">
          <p>{m.footer.credit}</p>
          <p>
            <ReportErrorLink
              label={m.footer.reportError}
              issueTitle={m.footer.issueTitle}
              issueBody={m.footer.issueBody}
            />
          </p>
        </footer>
      </body>
    </html>
  );
}
