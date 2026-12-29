import type { Metadata } from 'next';
import Link from 'next/link';
import '../crash/crash-stage.css';
import '../landing.css';
import './tax-loss.css';
import TaxTool from './TaxTool';

const URL_ = 'https://www.unstructuredalpha.com/tax-loss';
const TITLE = 'What is a losing stock worth on your taxes?';
const DESC = 'Put in the loss and the day you sell. See about how much tax it saves this year, and the first day you can buy the stock back without losing the deduction. Free.';
const IMG = { url: 'https://www.unstructuredalpha.com/tax-loss-og.png', width: 1200, height: 630, alt: TITLE };
const APP = 'https://app.unstructuredalpha.com/taxes?utm_source=tax_loss_page&utm_medium=owned&utm_campaign=taxes&utm_content=tool';

export const metadata: Metadata = {
  title: TITLE, description: DESC, alternates: { canonical: URL_ },
  keywords: ['tax loss harvesting calculator', 'wash sale calculator', 'wash sale 30 day rule', 'when can I buy a stock back', 'capital loss deduction'],
  openGraph: { type: 'website', url: URL_, siteName: 'Unstructured Alpha', title: TITLE, description: DESC, images: [IMG] },
  twitter: { card: 'summary_large_image', title: TITLE, description: DESC, images: [IMG.url] },
};

const FAQ = [
  { q: 'What is a wash sale?', a: 'Sell at a loss and buy the same stock within 30 days before or after, and the IRS disallows the loss for now. It is added to the cost of the new shares instead. It counts across all your accounts and your spouse’s, IRAs included, and reinvested dividends are purchases too. In an IRA the loss is gone for good.' },
  { q: 'What do I hold in the meantime?', a: 'Many people hold a fund covering the same sector, so they stay in the market. One company’s stock and a broad sector fund are not generally treated as substantially identical. Swapping one fund for a near-copy is a grey area, and the IRS has never drawn a bright line.' },
  { q: 'How much can I deduct?', a: 'Losses cancel capital gains first, with no limit. Then up to $3,000 a year of other income, or $1,500 if you are married filing separately. What is left carries to later years.' },
  { q: 'Is it free money?', a: 'Mostly it is a delay. The shares you buy back have a lower cost, so you owe more when you sell them at a gain. You keep the use of the money until then, and you come out ahead if your later tax rate is lower.' },
  { q: 'When is the deadline?', a: 'The sale has to trade by the last trading day of the year. For 2026 that is Thursday, December 31, before the 4pm close in New York.' },
];

export default function Page() {
  return (
    <div className="lab tl">
      <nav className="lab-nav is-over" aria-label="Main">
        <Link href="/" className="lab-brand" aria-label="Unstructured Alpha home"><i aria-hidden="true" />Unstructured Alpha</Link>
        <div><a className="lab-nav-go" href={APP}>Open the app</a></div>
      </nav>
      <main id="main" className="tl-main">
        <h1>{TITLE}</h1>
        <p className="lab-lead">Sell it, and the loss can cut this year&rsquo;s tax. Buy it back too soon, and it can&rsquo;t. Here are both numbers.</p>
        <TaxTool app={APP} />
        <p className="lab-fine">Counts long-term gains at 15%. Leaves out state tax and the 3.8% investment income tax. If you bought the same stock in the 30 days before you sell, the loss can be disallowed whatever date you buy back. A taxable account only. Arithmetic, not tax advice.</p>
        <h2>Fair questions</h2>
        <div className="lab-faq">{FAQ.map((f) => <details key={f.q}><summary>{f.q}</summary><p>{f.a}</p></details>)}</div>
        <p className="lab-fine">Sources: <a href="https://www.irs.gov/taxtopics/tc409">IRS Topic 409</a> and <a href="https://www.irs.gov/publications/p550">IRS Publication 550</a>.</p>
      </main>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify({ '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: FAQ.map((f) => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })) }) }} />
      <footer className="lab-foot"><p className="lab-links"><Link href="/">Home</Link><a href="/crash">How far did it fall?</a><a href="/earnings">Earnings dates</a><a href="https://app.unstructuredalpha.com/privacy-terms">Privacy and terms</a></p>
        <p>Unstructured Alpha is an educational tool. Nothing here is personalized financial, investment, tax or legal advice, or a recommendation to buy, sell or hold any security.</p></footer>
    </div>
  );
}
