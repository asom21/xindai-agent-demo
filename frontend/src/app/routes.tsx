import { Navigate, createBrowserRouter, type RouteObject } from "react-router-dom";

import { AgentHomePage } from "../pages/AgentHomePage";

interface PlaceholderPageOptions {
  title: string;
  description: string;
}

const placeholderPage = ({ title, description }: PlaceholderPageOptions) => (
  <main className="app-shell">
    <section className="page-placeholder" aria-labelledby="page-title">
      <p className="page-placeholder__eyebrow">信贷 Agent Demo</p>
      <h1 id="page-title">{title}</h1>
      <p>{description}</p>
    </section>
  </main>
);

export const appRoutes: RouteObject[] = [
  {
    path: "/",
    element: <AgentHomePage />,
  },
  {
    path: "/agents/fetch",
    element: placeholderPage({
      title: "取数 Agent",
      description: "取数交互将在后续任务中接入。",
    }),
  },
  {
    path: "/runs/:runId",
    element: placeholderPage({
      title: "运行记录",
      description: "运行详情将在后续任务中接入。",
    }),
  },
  { path: "*", element: <Navigate to="/" replace /> },
];

export const appRouter = createBrowserRouter(appRoutes);
