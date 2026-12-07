export function Feedback({ message, retry, retryLabel }: { message: string; retry?: () => void; retryLabel?: string }) {
  return (
    <div className="feedback" role="status">
      <p>{message}</p>
      {retry && <button className="outline-btn" onClick={retry}>{retryLabel}</button>}
    </div>
  );
}
