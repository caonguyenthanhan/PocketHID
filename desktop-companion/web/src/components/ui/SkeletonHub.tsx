export function SkeletonHub() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-white border-b border-slate-200 shadow-sm h-16 flex items-center px-4 sm:px-6 lg:px-8">
        <div className="ins-content flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 bg-slate-100 animate-pulse rounded-md" />
            <div className="h-4 w-28 bg-slate-100 animate-pulse rounded" />
            <div className="h-5 w-14 bg-slate-100 animate-pulse rounded-full" />
          </div>
          <div className="flex items-center gap-2">
            <div className="h-7 w-24 bg-slate-100 animate-pulse rounded-full" />
            <div className="h-9 w-24 bg-slate-100 animate-pulse rounded-lg" />
          </div>
        </div>
      </header>

      <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6">
        <div className="ins-content space-y-4">
          <p className="text-sm font-medium text-slate-600" role="status">
            Đang khởi động dịch vụ xử lý…
          </p>

          <div className="flex gap-2 border-b border-slate-200 pb-2">
            <div className="h-9 w-24 bg-slate-100 animate-pulse rounded-md" />
            <div className="h-9 w-28 bg-slate-100 animate-pulse rounded-md" />
            <div className="h-9 w-20 bg-slate-100 animate-pulse rounded-md" />
            <div className="h-9 w-20 bg-slate-100 animate-pulse rounded-md" />
            <div className="h-9 w-24 bg-slate-100 animate-pulse rounded-md" />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm p-4 space-y-3">
              <div className="h-4 w-32 bg-slate-100 animate-pulse rounded" />
              <div className="h-44 w-full bg-slate-100 animate-pulse rounded" />
              <div className="h-4 w-3/4 bg-slate-100 animate-pulse rounded" />
            </div>
            <div className="bg-white border border-slate-200 rounded-lg shadow-sm p-4 space-y-3">
              <div className="h-4 w-40 bg-slate-100 animate-pulse rounded" />
              <div className="h-9 w-full bg-slate-100 animate-pulse rounded" />
              <div className="h-9 w-full bg-slate-100 animate-pulse rounded" />
              <div className="h-9 w-2/3 bg-slate-100 animate-pulse rounded" />
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
