import { CircleAlert } from "lucide-react";
import { createBrowserRouter, isRouteErrorResponse, Link, useRouteError } from "react-router";
import { Shell } from "@/shell/shell";
import { Button } from "@/ui/button";
import { Empty, Loading } from "@/ui/display";

function Crashed() {
  const error = useRouteError();
  if (isRouteErrorResponse(error) && error.status === 404) return <Missing />;
  return (
    <Empty
      icon={<CircleAlert />}
      title="화면을 그리다 문제가 생겼습니다"
      action={<Button onClick={() => location.reload()}>새로 고침</Button>}
    >
      {error instanceof Error ? error.message : "알 수 없는 오류"}
    </Empty>
  );
}

const Missing = () => (
  <Empty
    icon={<CircleAlert />}
    title="없는 화면입니다"
    action={
      <Button asChild>
        <Link to="/">홈으로</Link>
      </Button>
    }
  />
);

export const router = createBrowserRouter([
  {
    element: <Shell />,
    errorElement: <Crashed />,
    HydrateFallback: Loading,
    children: [
      {
        errorElement: <Crashed />,
        children: [
          { index: true, lazy: () => import("@/pages/home") },
          { path: "runs", lazy: () => import("@/pages/runs") },
          { path: "runs/:id", lazy: () => import("@/pages/run") },
          { path: "approvals", lazy: () => import("@/pages/approvals") },
          { path: "knowledge", lazy: () => import("@/pages/knowledge") },
          { path: "agents", lazy: () => import("@/pages/agents") },
          { path: "evals", lazy: () => import("@/pages/evals") },
          { path: "evals/:id", lazy: () => import("@/pages/eval") },
          { path: "usage", lazy: () => import("@/pages/usage") },
          { path: "structure", lazy: () => import("@/pages/structure") },
          { path: "settings", lazy: () => import("@/pages/settings") },
          { path: "*", element: <Missing /> },
        ],
      },
    ],
  },
]);
