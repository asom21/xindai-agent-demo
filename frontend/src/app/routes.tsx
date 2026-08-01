import { Navigate, createBrowserRouter, type RouteObject } from "react-router-dom";

import { AgentHomePage } from "../pages/AgentHomePage";
import { FetchAgentPage } from "../pages/FetchAgentPage";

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
    element: <FetchAgentPage />,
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
