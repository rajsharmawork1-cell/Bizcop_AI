import { Link } from "react-router-dom";

const termsSections = [
  {
    title: "1. About these terms",
    body: [
      "These draft terms describe access to and use of BizScope AI, a business discovery and digital-presence review tool. By creating an account or using the service, you agree to follow these terms and applicable law. If you use BizScope for an organization, you confirm that you are authorized to do so.",
      "This document is an informational draft, not legal advice. Its application depends on your deployment, business practices and the laws in force. Have qualified Indian counsel review it before relying on it or publishing it as a final agreement.",
    ],
  },
  {
    title: "2. The service and its limits",
    body: [
      "BizScope can help search or import business listings, review publicly available website and social signals, produce scores and suggestions, and prepare reports or outreach drafts. It is a decision-support tool, not a guarantee of data accuracy, a security certification, legal advice, or a promise of leads, sales or business results.",
      "Automated checks are snapshots and may be incomplete, outdated or affected by third-party access restrictions. Verify material information independently before relying on it or sharing it with another person.",
    ],
  },
  {
    title: "3. Accounts and responsible use",
    body: [
      "Keep your sign-in details secure and provide accurate account information. Workspace administrators are responsible for assigning appropriate roles and managing access. Tell your administrator if you suspect unauthorized use.",
      "Use the service only for lawful purposes. Do not bypass access controls, interfere with the service, misuse personal information, or use data in a way that violates applicable law, source-provider terms, privacy rights or anti-spam requirements. You are responsible for reviewing and approving any outreach before sending it.",
    ],
  },
  {
    title: "4. Third-party sources and integrations",
    body: [
      "Discovery and analysis may rely on user imports, OpenStreetMap, Google Places, websites, social platforms, or other configured providers. Each provider has its own availability, terms, attribution and data-use limits. Your use of provider-sourced information must respect those requirements.",
      "If a Google Maps preview is enabled, the business name and available location details used in the map query are sent to Google Maps. The preview is optional and is only shown when the operator configures a Maps Embed API key.",
      "BizScope does not guarantee that any provider will return a result or continue to make a service available. Provider names and marks remain with their respective owners.",
    ],
  },
  {
    title: "5. Electronic records and communications",
    body: [
      "Account activity and submissions may be created and stored electronically. The Information Technology Act, 2000 and applicable rules address electronic records, electronic signatures and related matters in India. Whether a particular record or transaction is legally effective depends on the circumstances and applicable law; this clause does not itself create a digital signature or guarantee enforceability.",
    ],
  },
  {
    title: "6. Contact form, chatbot and personal information",
    body: [
      "If you contact us, the details you submit are stored in the database configured for this installation so the team can review and respond. Do not include passwords, payment-card details or other sensitive information in the form. Access to inquiry records should be limited by the operator to people who need them to respond.",
      "Questions submitted to the FAQ assistant are also stored in this installation’s configured database and local monitoring workbook and can be reviewed by platform administrators. Do not enter sensitive personal information in the chatbot. The assistant provides automated answers to common questions; it is not a private or confidential channel.",
      "The Digital Personal Data Protection Act, 2023 and rules or notifications made under it may apply to personal data processed through a particular deployment. Applicable requirements, commencement dates, notices, rights and retention practices must be assessed for that deployment. This short notice is not a complete privacy policy.",
    ],
  },
  {
    title: "7. Consumers and complaints",
    body: [
      "Where the service is offered to a consumer, applicable rights and obligations under the Consumer Protection Act, 2019 and related rules are not waived by these terms. The Information Technology (Intermediary Guidelines and Digital Media Ethics Code) Rules, 2021 apply only where their definitions and obligations cover the relevant service or activity; their mention here is not a claim that BizScope is an intermediary.",
      "For a question or complaint about this service, use the Contact section or contact the organization that operates your workspace. Any statutory consumer remedies remain available as provided by law.",
    ],
  },
  {
    title: "8. Availability, changes and suspension",
    body: [
      "The operator may update, maintain, restrict or suspend parts of the service to address security, legal, operational or provider issues. Where reasonably practical, material changes should be communicated to affected users. These terms do not remove rights that cannot be excluded under applicable law.",
    ],
  },
  {
    title: "9. Governing law",
    body: [
      "These draft terms are intended for an India-based service and should be interpreted consistently with applicable Indian law, including the Indian Contract Act, 1872 where relevant. Any dispute forum or process must be set in the final terms after legal review and must not limit non-waivable statutory rights.",
    ],
  },
];

export function TermsPage() {
  return (
    <main className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-4 sm:px-6">
          <Link className="font-semibold text-slate-900" to="/">
            BizScope AI
          </Link>
          <Link className="text-sm font-medium text-blue-700 hover:text-blue-900" to="/">
            Back to home
          </Link>
        </div>
      </header>
      <article className="mx-auto max-w-4xl px-4 py-12 sm:px-6 sm:py-16">
        <p className="text-sm font-semibold text-blue-700">India-focused draft</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight">Terms and conditions</h1>
        <p className="mt-3 text-sm text-slate-500">Draft for legal review · 22 December 2026</p>
        <div className="mt-7 rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm leading-6 text-amber-950">
          This is a starting point for discussion, not a legal opinion or a statement that the
          service already meets every legal requirement. Have an Indian lawyer review the terms,
          privacy notice, provider contracts and actual data practices before production use.
        </div>
        <div className="mt-10 space-y-9">
          {termsSections.map((section) => (
            <section key={section.title}>
              <h2 className="text-xl font-semibold text-slate-900">{section.title}</h2>
              {section.body.map((paragraph) => (
                <p key={paragraph} className="mt-3 leading-7 text-slate-700">
                  {paragraph}
                </p>
              ))}
            </section>
          ))}
        </div>
        <div className="mt-12 border-t border-slate-200 pt-6 text-sm text-slate-600">
          <Link className="font-medium text-blue-700 underline" to="/#contact">
            Contact us about these terms
          </Link>
        </div>
      </article>
    </main>
  );
}
