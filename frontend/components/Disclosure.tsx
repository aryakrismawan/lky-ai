export const DISCLOSURE =
  "This is an AI-generated historical persona simulation. Responses are not authentic statements by Lee Kuan Yew.";

export default function Disclosure({ warning }: { warning: string | null }) {
  return (
    <div className="border-b border-gold-600/25 bg-gold-500/[0.07] px-4 py-1.5 text-center text-[11.5px] leading-snug text-gold-300 md:px-6">
      <span aria-hidden className="mr-1.5">◆</span>
      {DISCLOSURE}
      {warning && (
        <span className="mt-0.5 block text-[11px] text-rust-400">
          Configuration notice: {warning}
        </span>
      )}
    </div>
  );
}
