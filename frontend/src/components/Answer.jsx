import ReactMarkdown from "react-markdown";

// Matches fenced code blocks and inline code, so we can skip them.
const CODE_RE = /(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g;

/**
 * The model cites sources as [1], [2]. Turn those into Markdown links
 * (#cite-1) everywhere EXCEPT inside code, where `arr[1]` must stay as it is.
 */
export function linkCitations(text, count) {
  return text
    .split(CODE_RE)
    .map((part, i) => {
      if (i % 2 === 1) return part; // odd indexes are the code parts captured by split
      return part.replace(/\[(\d+)\](?!\()/g, (match, n) =>
        Number(n) >= 1 && Number(n) <= count ? `[[${n}]](#cite-${n})` : match
      );
    })
    .join("");
}

export default function Answer({ text, sources = [], onCite }) {
  if (!text) return null;
  return (
    <div className="answer">
      <ReactMarkdown
        components={{
          a({ href, children }) {
            if (href?.startsWith("#cite-")) {
              const n = Number(href.slice(6));
              return (
                <button className="cite" onClick={() => onCite({ ...sources[n - 1], index: n })}>
                  {children}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {linkCitations(text, sources.length)}
      </ReactMarkdown>
    </div>
  );
}
