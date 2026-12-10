import { useEffect, useRef } from "react";
import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./lib/api";
import { useBootstrap } from "./lib/queries";
import { NUMBERED_PAGES, NUMBERED_PAGE_MAX, lastPageHash, rememberLastPage, useRoute, settingsHash } from "./lib/router";
import { useServerEvents } from "./lib/useEvents";
import { useUiStore } from "./stores/ui";
import { toast } from "./stores/toasts";
import { AppShell } from "./components/AppShell";
import { Onboarding } from "./components/Onboarding";
import { Toaster } from "./components/Toaster";
import { Logo } from "./components/Logo";
import { Button, Card, CardBody, PageMetaProvider, Spinner, TooltipProvider } from "./components/ui";
import { OverviewPage } from "./pages/Overview";
import { GeneratePage } from "./pages/Generate";
import { QueuePage } from "./pages/Queue";
import { SettingsPage } from "./pages/Settings";
import { SoonPage } from "./pages/Soon";
import { LibraryPage } from "./pages/Library";
import { AssetsPage } from "./pages/Assets";
import { PresetsPage } from "./pages/Presets";

export default function App() {
  const bootstrapQuery = useBootstrap();
  const queryClient = useQueryClient();
  const reduceMotion = useUiStore((state) => state.reduceMotion);
  const wizardDismissed = useUiStore((state) => state.wizardDismissed);
  const dismissWizard = useUiStore((state) => state.dismissWizard);
  const { route, navigate } = useRoute();
  useServerEvents();

  // "上次打开的页面" is only restored once per launch, and only when the window
  // opened without an explicit hash. The hash is recorded on navigation, so the
  // initial blank load cannot overwrite the remembered page.
  const restoreHandled = useRef(false);
  const startPage = bootstrapQuery.data?.settings.settings.ui.startPage ?? "overview";
  useEffect(() => {
    if (!bootstrapQuery.data || restoreHandled.current) return;
    restoreHandled.current = true;
    if (startPage !== "last") return;
    const current = window.location.hash;
    if (current && current !== "#" && current !== "#/") return;
    const target = lastPageHash();
    if (target) navigate(target);
  }, [bootstrapQuery.data, startPage, navigate]);

  useEffect(() => {
    const onHashChange = () => rememberLastPage(window.location.hash);
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.reduceMotion = reduceMotion ? "true" : "false";
  }, [reduceMotion]);

  // Check for a newer engine once per launch (the backend caches the answer).
  const checkOnStart = bootstrapQuery.data?.settings.settings.ui.checkOnStart !== false;
  const engineReady = Boolean(bootstrapQuery.data?.engine?.active);
  useEffect(() => {
    if (!bootstrapQuery.data || !checkOnStart || !engineReady) return;
    let cancelled = false;
    api
      .checkUpdate(false)
      .then((result) => {
        if (cancelled || !result.check.updateAvailable) return;
        toast.info(`发现新引擎 ${result.check.latest}`, "可在「设置 → 引擎」更新");
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [bootstrapQuery.data, checkOnStart, engineReady]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === ",") {
        event.preventDefault();
        navigate(settingsHash("general"));
        return;
      }
      // Ctrl+1 … Ctrl+8 jump between the numbered pages. Digits never collide
      // with typing in a field, so this does not need a focus guard. The upper
      // bound follows NUMBERED_PAGES so adding a page only touches router.ts.
      if (
        (event.ctrlKey || event.metaKey) &&
        !event.altKey &&
        !event.shiftKey &&
        new RegExp(`^[1-${NUMBERED_PAGE_MAX}]$`).test(event.key)
      ) {
        const page = NUMBERED_PAGES[Number(event.key) - 1];
        if (!page) return;
        event.preventDefault();
        navigate(page.hash);
        return;
      }
      // F5 refreshes cached server state instead of reloading the WebView. The
      // browser default would drop the SPA back to the boot screen and lose the
      // unsaved workbench draft, so it is always intercepted.
      if (event.key === "F5" && !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey) {
        event.preventDefault();
        void queryClient.invalidateQueries();
        toast.info("已刷新当前数据", "重新从本地服务读取");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, queryClient]);

  if (bootstrapQuery.isLoading) {
    return (
      <div className="boot-screen">
        <div className="boot-logo">
          <Logo size={56} />
        </div>
        <h1>Tela Desktop</h1>
        <div className="boot-status">
          <Spinner size={16} />
          正在连接本地服务…
        </div>
        <p className="muted small">首次启动会读取硬件与引擎状态。</p>
      </div>
    );
  }

  if (bootstrapQuery.isError || !bootstrapQuery.data) {
    const error = bootstrapQuery.error;
    const message = error instanceof ApiError ? error.message : error instanceof Error ? error.message : "无法连接到本地服务";
    const detail = error instanceof ApiError ? error.detail : "";
    return (
      <div className="boot-screen">
        <Card className="boot-error">
          <CardBody>
            <h1>加载失败</h1>
            <p className="muted">本地 API 未响应。请检查应用日志后重试。</p>
            <pre className="boot-error-detail">{message}{detail ? `\n${detail}` : ""}</pre>
            <div className="row gap-2">
              <Button variant="primary" onClick={() => void bootstrapQuery.refetch()}>
                重试
              </Button>
              <Button variant="ghost" onClick={() => window.location.reload()}>
                重新加载界面
              </Button>
            </div>
          </CardBody>
        </Card>
      </div>
    );
  }

  const bootstrap = bootstrapQuery.data;

  const page = (() => {
    switch (route.name) {
      case "generate":
        return <GeneratePage bootstrap={bootstrap} onNavigate={navigate} />;
      case "queue":
        return <QueuePage key={route.jobId} initialJobId={route.jobId} />;
      case "library":
        return <LibraryPage key={route.itemId} initialItemId={route.itemId} onNavigate={navigate} />;
      case "assets":
        // `#/assets/downloads` is the same page with the download centre open.
        return (
          <AssetsPage
            key={route.key}
            bootstrap={bootstrap}
            onNavigate={navigate}
            initialDownloads={route.key === "downloads"}
          />
        );
      case "presets":
        return <PresetsPage onNavigate={navigate} />;
      case "settings":
        return <SettingsPage tab={route.tab} bootstrap={bootstrap} onNavigate={navigate} />;
      case "soon":
        return <SoonPage pageKey={route.key} onNavigate={navigate} />;
      case "overview":
        return <OverviewPage bootstrap={bootstrap} onNavigate={navigate} />;
      default:
        return (
          <div className="page">
            <Card>
              <CardBody>
                <h2>页面不存在</h2>
                <p className="muted">未知路由：{route.name === "notfound" ? route.hash : ""}</p>
                <Button onClick={() => navigate("#/")}>返回总览</Button>
              </CardBody>
            </Card>
          </div>
        );
    }
  })();

  return (
    <TooltipProvider>
      <PageMetaProvider>
        <AppShell bootstrap={bootstrap} route={route} onNavigate={navigate}>
          {page}
        </AppShell>
        <Onboarding open={bootstrap.firstRun && !wizardDismissed} bootstrap={bootstrap} onClose={dismissWizard} />
        <Toaster />
      </PageMetaProvider>
    </TooltipProvider>
  );
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export function Root() {
  return (
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  );
}
