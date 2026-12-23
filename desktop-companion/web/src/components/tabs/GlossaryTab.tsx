import { useEffect, useMemo, useState } from 'react';
import { BookOpen, Clock, Layers, Plus, RotateCcw, Save, Trash2 } from 'lucide-react';
import {
  formatAliasesToText,
  formatRelativeTime,
  parseAliasesText,
  parseKeywordsText,
} from '../../lib/format';
import type { GlossaryPack, GlossaryState } from '../../types/api';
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
    enabled_glossary_packs?: string[];
    custom_glossary_packs?: Array<{
      id: string;
      name: string;
      enabled: boolean;
      keywords: string[];
      aliases: Record<string, string>;
    }>;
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
  const [enabledPacks, setEnabledPacks] = useState<string[]>(
    glossary.enabled_glossary_packs ?? ['programming_ai'],
  );
  const [customPacks, setCustomPacks] = useState<GlossaryPack[]>(
    glossary.custom_glossary_packs ?? [],
  );
  const [newPackName, setNewPackName] = useState('');
  const [newPackKeywords, setNewPackKeywords] = useState('');
  const [newPackAliases, setNewPackAliases] = useState('');
  const [keywordsText, setKeywordsText] = useState(glossary.user_keywords.join('\n'));
  const [aliasesText, setAliasesText] = useState(formatAliasesToText(glossary.user_aliases));
  const [defaultsLoadedNotice, setDefaultsLoadedNotice] = useState(false);

  useEffect(() => {
    setGlossaryEnabled(glossary.glossary_enabled);
    setDomainContextEnabled(glossary.domain_context_enabled);
    setEnabledPacks(glossary.enabled_glossary_packs ?? ['programming_ai']);
    setCustomPacks(glossary.custom_glossary_packs ?? []);
    setKeywordsText(glossary.user_keywords.join('\n'));
    setAliasesText(formatAliasesToText(glossary.user_aliases));
    setDefaultsLoadedNotice(false);
  }, [glossary]);

  const builtinPacks = glossary.builtin_glossary_packs ?? [];

  const handleToggleBuiltinPack = (packId: string) => {
    setEnabledPacks((prev) =>
      prev.includes(packId) ? prev.filter((id) => id !== packId) : [...prev, packId],
    );
  };

  const handleToggleCustomPack = (packId: string) => {
    setCustomPacks((prev) =>
      prev.map((p) => (p.id === packId ? { ...p, enabled: p.enabled === false } : p)),
    );
  };

  const handleDeleteCustomPack = (packId: string) => {
    setCustomPacks((prev) => prev.filter((p) => p.id !== packId));
  };

  const handleAddCustomPack = () => {
    const cleanName = newPackName.trim();
    if (!cleanName) return;
    const slug =
      cleanName
        .toLowerCase()
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-|-$/g, '') || 'custom';
    const uniqueId = `${slug}-${Date.now().toString(36).slice(-4)}`;
    const kws = newPackKeywords
      .split(/[\n,]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const parsedPackAliases = parseAliasesText(newPackAliases);
    setCustomPacks((prev) => [
      ...prev,
      {
        id: uniqueId,
        name: cleanName,
        enabled: true,
        keywords: kws,
        aliases: parsedPackAliases.aliases,
      },
    ]);
    setNewPackName('');
    setNewPackKeywords('');
    setNewPackAliases('');
  };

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
      enabled_glossary_packs: enabledPacks,
      custom_glossary_packs: customPacks.map((p) => ({
        id: p.id,
        name: p.name,
        enabled: p.enabled !== false,
        keywords: p.keywords,
        aliases: p.aliases,
      })),
      user_keywords: parsedKeywords,
      user_aliases: parsedAliases.aliases,
    });
    setDefaultsLoadedNotice(false);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">Từ điển cá nhân</h1>
          <p className="text-sm text-muted mt-0.5">
            Tự sửa lỗi nhận diện tức thời và đồng bộ hai chiều ĐT ↔ PC.
          </p>
        </div>
        <Badge tone="info">
          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
          <span className="tabular-nums">
            Đồng bộ: {formatRelativeTime(glossary.updated_at)}
          </span>
        </Badge>
      </div>

      <Card
        title="Bộ thuật ngữ theo lĩnh vực"
        subtitle="Bật sẵn bộ ngôn ngữ Việt–Anh bạn hay nói xen hoặc tạo thêm bộ tùy chỉnh (Custom)."
      >
        <div className="space-y-4">
          {builtinPacks.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {builtinPacks.map((pack) => {
                const active = enabledPacks.includes(pack.id);
                return (
                  <button
                    key={pack.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => handleToggleBuiltinPack(pack.id)}
                    className={`text-left p-3 rounded-lg border transition focus:outline-none focus:ring-2 focus:ring-focus ${
                      active
                        ? 'border-accent bg-accent-soft text-ink'
                        : 'border-line bg-surface2 text-muted hover:border-control-border'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold inline-flex items-center gap-1.5">
                        <Layers className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                        <span>{pack.name}</span>
                      </span>
                      <Badge tone={active ? 'success' : 'idle'}>
                        {active ? 'Đang bật' : 'Tắt'}
                      </Badge>
                    </div>
                    {pack.description && (
                      <p className="text-xs text-muted mt-1 leading-relaxed">
                        {pack.description}
                      </p>
                    )}
                    <p className="text-[11px] text-muted mt-1.5 tabular-nums">
                      {pack.keywords.length} từ khóa · {Object.keys(pack.aliases).length} mẫu nghe nhầm
                    </p>
                  </button>
                );
              })}
            </div>
          )}

          {customPacks.length > 0 && (
            <div className="space-y-2 pt-2 border-t border-line-subtle">
              <span className="text-xs font-semibold text-muted uppercase tracking-wider">
                Bộ tùy chỉnh của bạn
              </span>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {customPacks.map((pack) => {
                  const active = pack.enabled !== false;
                  return (
                    <div
                      key={pack.id}
                      className="flex items-center justify-between gap-2 p-2.5 rounded-lg border border-line bg-surface2"
                    >
                      <button
                        type="button"
                        onClick={() => handleToggleCustomPack(pack.id)}
                        className="text-left min-w-0 flex-1"
                      >
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-ink truncate">
                            {pack.name}
                          </span>
                          <Badge tone={active ? 'success' : 'idle'}>
                            {active ? 'Bật' : 'Tắt'}
                          </Badge>
                        </div>
                        <p className="text-[11px] text-muted tabular-nums">
                          {pack.keywords.length} từ khóa · {Object.keys(pack.aliases).length} alias
                        </p>
                      </button>
                      <button
                        type="button"
                        aria-label={`Xóa bộ ${pack.name}`}
                        title="Xóa bộ tùy chỉnh"
                        onClick={() => handleDeleteCustomPack(pack.id)}
                        className="p-1.5 rounded-md text-muted hover:text-danger hover:bg-surface transition"
                      >
                        <Trash2 className="w-4 h-4" aria-hidden="true" />
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="pt-3 border-t border-line-subtle grid grid-cols-1 md:grid-cols-12 gap-2 items-end">
            <div className="md:col-span-3">
              <label
                htmlFor="new-pack-name"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Tên bộ Custom
              </label>
              <input
                id="new-pack-name"
                value={newPackName}
                onChange={(e) => setNewPackName(e.target.value)}
                placeholder="VD: Thiết kế UI / Finance"
                className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-focus"
              />
            </div>
            <div className="md:col-span-4">
              <label
                htmlFor="new-pack-keywords"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Từ khóa (phẩy hoặc dòng mới)
              </label>
              <input
                id="new-pack-keywords"
                value={newPackKeywords}
                onChange={(e) => setNewPackKeywords(e.target.value)}
                placeholder="Figma, Design System, ROI"
                className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-focus"
              />
            </div>
            <div className="md:col-span-3">
              <label
                htmlFor="new-pack-aliases"
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Alias (nghe nhầm = đúng)
              </label>
              <input
                id="new-pack-aliases"
                value={newPackAliases}
                onChange={(e) => setNewPackAliases(e.target.value)}
                placeholder="phích ma = Figma"
                className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink placeholder:text-muted font-mono focus:outline-none focus:ring-2 focus:ring-focus"
              />
            </div>
            <div className="md:col-span-2">
              <Button
                variant="secondary"
                disabled={!newPackName.trim()}
                onClick={handleAddCustomPack}
                className="w-full"
              >
                <Plus className="w-4 h-4" aria-hidden="true" />
                <span>Thêm bộ</span>
              </Button>
            </div>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card
          className="lg:col-span-8"
          title="Cấu hình thuật ngữ &amp; sửa lỗi"
          subtitle="Mỗi dòng một mục; từ điển áp dụng cục bộ ngay trước khi gõ."
        >
          <div className="space-y-4">
            <div className="divide-y divide-line-subtle border-b border-line-subtle pb-2">
              <Toggle
                checked={glossaryEnabled}
                onChange={setGlossaryEnabled}
                label="Tự sửa lỗi theo từ điển"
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
                    className="text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    Từ khóa chuyên ngành
                  </label>
                  <span className="text-xs text-muted tabular-nums">
                    {parsedKeywords.length}/80
                  </span>
                </div>
                <textarea
                  id="glossary-keywords"
                  rows={10}
                  value={keywordsText}
                  onChange={(e) => setKeywordsText(e.target.value)}
                  placeholder="Mỗi từ khóa trên một dòng..."
                  className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface text-ink placeholder:text-muted font-mono focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
                />
              </div>

              <div>
                <div className="flex items-baseline justify-between mb-1">
                  <label
                    htmlFor="glossary-aliases"
                    className="text-xs font-semibold text-muted uppercase tracking-wider"
                  >
                    Sửa lỗi (nghe nhầm = từ đúng)
                  </label>
                  <span className="text-xs text-muted tabular-nums">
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
                  className={`w-full px-3 py-2 text-sm rounded-lg border bg-surface text-ink placeholder:text-muted font-mono focus:outline-none focus:ring-2 ${
                    hasAliasError
                      ? 'border-danger-solid focus:ring-danger-solid focus:border-danger-solid'
                      : 'border-control-border focus:ring-focus focus:border-focus'
                  }`}
                />
                {hasAliasError && (
                  <p className="mt-1 text-xs text-danger">
                    Sai cú pháp tại dòng {parsedAliases.invalidLines.join(', ')}. Dùng định dạng{' '}
                    <span className="font-mono">nghe nhầm = từ đúng</span>.
                  </p>
                )}
              </div>
            </div>

            {defaultsLoadedNotice && (
              <p className="text-xs text-warning bg-warning-bg border border-warning-border rounded-lg px-3 py-2">
                Đã nạp bộ từ điển mặc định vào ô soạn thảo. Bấm &ldquo;Lưu &amp; Đồng bộ
                ĐT↔PC&rdquo; để ghi đè và gửi sang điện thoại.
              </p>
            )}

            <div className="pt-2 border-t border-line-subtle flex flex-wrap items-center justify-end gap-2">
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
                className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1"
              >
                Cửa sổ đang mở
              </label>
              <input
                id="active-window-title"
                readOnly
                value={glossary.window_title || 'Chưa ghi nhận cửa sổ'}
                title={glossary.window_title || 'Chưa ghi nhận cửa sổ'}
                className="w-full px-3 py-2 text-sm rounded-lg border border-control-border bg-surface2 text-ink font-mono truncate focus:outline-none focus:ring-2 focus:ring-focus focus:border-focus"
              />
            </div>

            <div>
              <span className="text-xs font-semibold text-muted uppercase tracking-wider block mb-1">
                Lần đồng bộ cuối
              </span>
              <p className="text-sm text-ink-body tabular-nums">
                {formatRelativeTime(glossary.updated_at)}
              </p>
            </div>

            <div>
              <span className="text-xs font-semibold text-muted uppercase tracking-wider block mb-2">
                3 câu gần nhất
              </span>
              {glossary.recent_sentences.length === 0 ? (
                <div className="border border-dashed border-line rounded-lg p-4 text-center space-y-1.5">
                  <BookOpen className="w-5 h-5 text-muted mx-auto" aria-hidden="true" />
                  <p className="text-xs text-muted">
                    Chưa có câu ngữ cảnh nào trong phiên này.
                  </p>
                </div>
              ) : (
                <ul className="space-y-2">
                  {glossary.recent_sentences.slice(-3).map((sentence, idx) => (
                    <li
                      key={`${idx}-${sentence.slice(0, 16)}`}
                      className="text-xs text-ink-body bg-surface2 border border-line rounded-lg px-3 py-2 leading-relaxed break-words"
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
