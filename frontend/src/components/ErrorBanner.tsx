export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div role="alert" className="mb-6 rounded-[3px] border border-bad px-4 py-3 text-sm text-bad">
      {message}
    </div>
  );
}
