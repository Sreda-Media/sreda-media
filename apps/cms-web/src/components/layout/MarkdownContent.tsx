import directives from "@sreda/remark-directives";
import { Component, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";

import { describeMarkdownError } from "@/lib/markdownDiagnostics";

const REMARK_PLUGINS = [directives];

interface MarkdownErrorBoundaryProps {
  children: ReactNode;
}

interface MarkdownErrorBoundaryState {
  error: unknown;
  hasError: boolean;
}

export function MarkdownErrorAlert({ error }: { error: unknown }) {
  return (
    <div
      role="alert"
      className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"
    >
      <p className="font-semibold">Не удалось показать предпросмотр</p>
      <p className="mt-1">{describeMarkdownError(error)}</p>
    </div>
  );
}

/**
 * Ловит исключения `file.fail` из remark-плагина во время React-рендера,
 * чтобы ошибка одного превью не роняла редактор.
 */
class MarkdownErrorBoundary extends Component<
  MarkdownErrorBoundaryProps,
  MarkdownErrorBoundaryState
> {
  state: MarkdownErrorBoundaryState = { error: null, hasError: false };

  static getDerivedStateFromError(error: unknown): MarkdownErrorBoundaryState {
    return { error, hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return <MarkdownErrorAlert error={this.state.error} />;
    }
    return this.props.children;
  }
}

interface MarkdownContentProps {
  markdown: string;
}

export function MarkdownContent({ markdown }: MarkdownContentProps) {
  return (
    <div className="prose prose-slate max-w-none dark:prose-invert prose-headings:font-semibold prose-p:leading-relaxed">
      <MarkdownErrorBoundary key={markdown}>
        <ReactMarkdown remarkPlugins={REMARK_PLUGINS}>{markdown}</ReactMarkdown>
      </MarkdownErrorBoundary>
    </div>
  );
}
