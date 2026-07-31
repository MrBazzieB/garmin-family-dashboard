import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"

// Renders LLM output (coach chat, chart explanations). react-markdown
// escapes raw HTML by default, so model output can't inject markup.
export function Markdown({ children }: { children: string }) {
  return (
    <div className="markdown text-sm">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  )
}
