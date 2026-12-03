const STARTERS = [
  "What makes a nation successful?",
  "What is the difference between a good leader and a great leader?",
  "Why did Singapore succeed economically?",
  "What is your perspective on the future of Southeast Asia?",
  "What should young people understand about power and human nature?",
  "Was Lee Kuan Yew's approach to democracy justified?",
];

export default function WelcomeScreen({ onAsk, disabled }: { onAsk: (q: string) => void; disabled: boolean }) {
  return (
    <div className="mx-auto flex min-h-full max-w-3xl flex-col justify-center px-5 py-10 md:px-8">
      <div className="mb-3 flex items-center gap-3 text-gold-500">
        <span className="h-px w-10 bg-gold-600" />
        <span className="text-[11px] uppercase tracking-[0.25em]">1923 – 2015 · Singapore</span>
      </div>
      <h2 className="font-display text-4xl font-semibold leading-tight text-cream-50 md:text-5xl">
        Conversations Through the Lens of Lee Kuan Yew
      </h2>
      <p className="mt-4 max-w-2xl font-serif text-[1.05rem] leading-relaxed text-cream-200">
        Explore leadership, geopolitics, history, economics, and human nature through an AI simulation informed by Lee
        Kuan Yew&apos;s documented speeches, writings, and philosophy.
      </p>

      <div className="mt-8 grid gap-2.5 sm:grid-cols-2">
        {STARTERS.map((q) => (
          <button
            key={q}
            onClick={() => onAsk(q)}
            disabled={disabled}
            className="group rounded-lg border border-ink-600/80 bg-ink-850 px-4 py-3 text-left text-sm text-cream-100 transition hover:border-gold-500/70 hover:bg-ink-800 disabled:opacity-50"
          >
            <span className="mr-2 text-gold-500 transition group-hover:text-gold-300">→</span>
            {q}
          </button>
        ))}
      </div>

      <div className="mt-10 grid gap-4 border-t border-ink-700 pt-6 text-xs leading-relaxed text-slate-muted sm:grid-cols-3">
        <div>
          <p className="mb-1 font-medium uppercase tracking-wider text-cream-300">Grounded</p>
          Answers retrieve archived speech transcripts and reference works before responding, and cite them.
        </div>
        <div>
          <p className="mb-1 font-medium uppercase tracking-wider text-cream-300">Transparent</p>
          Primary sources (his own words) are distinguished from third-party accounts and from AI analysis.
        </div>
        <div>
          <p className="mb-1 font-medium uppercase tracking-wider text-cream-300">Bounded</p>
          He died in March 2015. Views on later events are labelled as analysis or speculation, never as his.
        </div>
      </div>
    </div>
  );
}
