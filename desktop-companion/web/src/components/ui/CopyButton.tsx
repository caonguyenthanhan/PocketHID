import { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { copyToClipboard } from '../../lib/host';
import { Button } from './Button';

export interface CopyButtonProps {
  value: string;
  label: string;
  compact?: boolean;
  disabled?: boolean;
}

export function CopyButton({ value, label, compact = true, disabled = false }: CopyButtonProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    const ok = await copyToClipboard(value);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  };

  if (compact) {
    return (
      <Button
        variant="icon"
        aria-label={copied ? `Đã chép ${label}` : `Chép ${label}`}
        title={copied ? 'Đã chép' : `Chép ${label}`}
        disabled={disabled || !value}
        onClick={() => void handleCopy()}
      >
        {copied ? (
          <Check className="w-4 h-4 text-emerald-700" aria-hidden="true" />
        ) : (
          <Copy className="w-4 h-4" aria-hidden="true" />
        )}
      </Button>
    );
  }

  return (
    <Button
      variant="secondary"
      disabled={disabled || !value}
      onClick={() => void handleCopy()}
    >
      {copied ? (
        <Check className="w-4 h-4 text-emerald-700" aria-hidden="true" />
      ) : (
        <Copy className="w-4 h-4" aria-hidden="true" />
      )}
      <span>{copied ? 'Đã chép' : label}</span>
    </Button>
  );
}
