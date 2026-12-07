import { Icon } from "../components/ui";
import { useApp } from "../context";

export function ErrorCard({ text, onRetry }: { text: string; onRetry: () => void }) {
  const { t } = useApp();
  return (
    <div className="card error-card" role="alert">
      <Icon name="alert" /> <span>{text}</span>
      <button type="button" className="btn btn-small" onClick={onRetry}>{t("common.retry")}</button>
    </div>
  );
}
