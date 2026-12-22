interface PanelProps extends React.HTMLAttributes<HTMLElement> {
  title: string;
  aside?: React.ReactNode;
}

/** A titled region of the terminal; its children fill the remaining height. */
export function Panel({ title, aside, children, className = "", ...rest }: PanelProps) {
  return (
    <section aria-label={title} className={`flex min-h-0 min-w-0 flex-col bg-panel ${className}`} {...rest}>
      <div className="flex h-8 shrink-0 items-center justify-between gap-2 px-3">
        <h2 className="font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
