import { useEffect, useMemo, useState } from 'react';
import { BookOpen, Clock, RotateCcw, Save } from 'lucide-react';
import {
  formatAliasesToText,
  formatRelativeTime,
  parseAliasesText,
  parseKeywordsText,
} from '../../lib/format';
import type { GlossaryState } from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { Toggle } from '../ui/Toggle';

export interface GlossaryTabProps {
  glossary: GlossaryState;
  saving: boolean;
  restoring: boolean;
  onSave: (payload: {
    glossary_enabled: boolean;
    domain_context_enabled: boolean;
    user_keywords: string[];
    user_aliases: Record<string, string>;
  }) => Promise<void>;
  onRestoreDefaults: () => Promise<{
    user_keywords: string[];
    user_aliases: Record<string, string>;
  }>;
}

export function GlossaryTab({
  glossary,
  saving,
  restoring,
  onSave,
  onRestoreDefaults,
}: GlossaryTabProps) {
  const [glossaryEnabled, setGlossaryEnabled] = useState(glossary.glossary_enabled);
  const [domainContextEnabled, setDomainContextEnabled] = useState(
    glossary.domain_context_enabled,
  );
  const [keywordsText, setKeywordsText] = useState(glossary.user_keywords.join('\n'));
  const [aliasesText, setAliasesText] = useState(formatAliasesToText(glossary.user_aliases));
  const [defaultsLoadedNotice, setDefaultsLoadedNotice] = useState(false);

  useEffect(() => {
    setGlossaryEnabled(glossary.glossary_enabled);
    setDomainContextEnabled(glossary.domain_context_enabled);
    setKeywordsText(glossary.user_keywords.join('\n'));
    setAliasesText(formatAliasesToText(glossary.user_aliases));
    setDefaultsLoadedNotice(false);
  }, [glossary]);

  const parsedKeywords = useMemo(() => parseKeywordsText(keywordsText), [keywordsText]);
  const parsedAliases = useMemo(() => parseAliasesText(aliasesText), [aliasesText]);
  const hasAliasError = parsedAliases.invalidLines.length > 0;

  const handleRestore = async () => {
    const defaults = await onRestoreDefaults();
    setKeywordsText(defaults.user_keywords.join('\n'));
    setAliasesText(formatAliasesToText(defaults.user_aliases));
    setDefaultsLoadedNotice(true);
  };

  const handleSave = async () => {
    if (hasAliasError) return;
    await onSave({
      glossary_enabled: glossaryEnabled,
      domain_context_enabled: domainContextEnabled,
      user_keywords: parsedKeywords,
      user_aliases: parsedAliases.aliases,
    });
    setDefaultsLoadedNotice(false);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Từ điển cá nhân</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Tự sửa lỗi nhận diện tức thời (0 ms) và đồng bộ hai chiều ĐT ↔ PC.
          </p>
        </div>
        <Badge tone="info">
          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
          <span className="tabular-nums">
            Đồng bộ: {formatRelativeTime(glossary.updated_at)}
          </span>
        </Badge>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card
          className="lg:col-span-8"
          title="Cấu hình thuật ngữ &amp; sửa lỗi"
          subtitle="Mỗi dòng một mục; từ điển áp dụng ngay mà không tốn thêm RAM."
        >
          <div className="space-y-4">
            <div className="divide-y divide-slate-100 border-b border-slate-100 pb-2">
              <Toggle
                checked={glossaryEnabled}
                onChange={setGlossaryEnabled}
                label="Tự sửa lỗi 0 ms theo từ điển"
                description="Tự động thay cụm từ nghe nhầm sang thuật ngữ đúng có bảo vệ ranh giới từ."
              />
              <Toggle
                checked={domainContextEnabled}
                onChange={setDomainContextEnabled}
                label="Ngữ cảnh miền ứng dụng (Domain Context)"
                description="Kèm từ khóa và cửa sổ hiện tại (chỉ nội bộ, không chụp ảnh màn hình)."
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <div className="flex items-baseline justify-between mb-1">
                  <label
                    htmlFor="glossary-keywords"
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Từ khóa chuyên ngành
                  </label>
                  <span className="text-xs text-slate-500 tabular-nums">
                    {parsedKeywords.length}/80
                  </span>
                </div>
                <textarea
                  id="glossary-keywords"
                  rows={10}
                  value={keywordsText}
                  onChange={(e) => setKeywordsText(e.target.value)}
                  placeholder="Mỗi từ khóa trên một dòng..."
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-white text-slate-900 placeholder:text-slate-400 font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                />
              </div>

              <div>
                <div className="flex items-baseline justify-between mb-1">
                  <label
                    htmlFor="glossary-aliases"
                    className="text-xs font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Sửa lỗi (nghe nhầm = từ đúng)
                  </label>
                  <span className="text-xs text-slate-500 tabular-nums">
                    {Object.keys(parsedAliases.aliases).length}/150
                  </span>
                </div>
                <textarea
                  id="glossary-aliases"
                  rows={10}
                  value={aliasesText}
                  onChange={(e) => setAliasesText(e.target.value)}
                  placeholder="nghe nhầm = từ đúng"
                  aria-invalid={hasAliasError}
                  className={`w-full px-3 py-2 text-sm rounded-lg border bg-white text-slate-900 placeholder:text-slate-400 font-mono focus:outline-none focus:ring-2 ${
                    hasAliasError
                      ? 'border-red-500 focus:ring-red-500 focus:border-red-500'
                      : 'border-slate-200 focus:ring-blue-500 focus:border-blue-500'
                  }`}
                />
                {hasAliasError && (
                  <p className="mt-1 text-xs text-red-600">
                    Sai cú pháp tại dòng {parsedAliases.invalidLines.join(', ')}. Dùng định dạng{' '}
                    <span className="font-mono">nghe nhầm = từ đúng</span>.
                  </p>
                )}
              </div>
            </div>

            {defaultsLoadedNotice && (
              <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                Đã nạp bộ từ điển mặc định vào ô soạn thảo. Bấm &ldquo;Lưu &amp; Đồng bộ
                ĐT↔PC&rdquo; để ghi đè và gửi sang điện thoại.
              </p>
            )}

            <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-end gap-2">
              <Button
                variant="secondary"
                loading={restoring}
                onClick={() => void handleRestore()}
              >
                {!restoring && <RotateCcw className="w-4 h-4" aria-hidden="true" />}
                <span>{restoring ? 'Đang nạp…' : 'Khôi phục mặc định'}</span>
              </Button>
              <Button
                variant="primary"
                loading={saving}
                disabled={hasAliasError}
                onClick={() => void handleSave()}
              >
                {!saving && <Save className="w-4 h-4" aria-hidden="true" />}
                <span>{saving ? 'Đang đồng bộ…' : 'Lưu & Đồng bộ ĐT↔PC'}</span>
              </Button>
            </div>
          </div>
        </Card>

        <Card
          className="lg:col-span-4"
          title="Ngữ cảnh trực tiếp"
          subtitle="Chỉ lưu cục bộ trong bộ nhớ để tăng độ chính xác nhận diện."
        >
          <div className="space-y-4">
            <div>
              <label
                htmlFor="active-window-title"
                className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1"
              >
                Cửa sổ đang mở
              </label>
              <input
                id="active-window-title"
                readOnly
                value={glossary.window_title || 'Chưa ghi nhận cửa sổ'}
                title={glossary.window_title || 'Chưa ghi nhận cửa sổ'}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 bg-slate-50 text-slate-900 font-mono truncate focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
            </div>

            <div>
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-1">
                Lần đồng bộ cuối
              </span>
              <p className="text-sm text-slate-700 tabular-nums">
                {formatRelativeTime(glossary.updated_at)}
              </p>
            </div>

            <div>
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block mb-2">
                3 câu gần nhất
              </span>
              {glossary.recent_sentences.length === 0 ? (
                <div className="border border-dashed border-slate-200 rounded-lg p-4 text-center space-y-1.5">
                  <BookOpen className="w-5 h-5 text-slate-400 mx-auto" aria-hidden="true" />
                  <p className="text-xs text-slate-500">
                    Chưa có câu ngữ cảnh nào trong phiên này.
                  </p>
                </div>
              ) : (
                <ul className="space-y-2">
                  {glossary.recent_sentences.slice(-3).map((sentence, idx) => (
                    <li
                      key={`${idx}-${sentence.slice(0, 16)}`}
                      className="text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 leading-relaxed break-words"
                    >
                      {sentence}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
