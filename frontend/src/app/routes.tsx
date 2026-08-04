import { Navigate, createBrowserRouter, type RouteObject } from "react-router-dom";

import { AgentHomePage } from "../pages/AgentHomePage";
import { FetchAgentPage } from "../pages/FetchAgentPage";
import { RunTracePage } from "../pages/RunTracePage";
import { SkillOpsPage } from "../pages/SkillOpsPage";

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
    element: <RunTracePage />,
  },
  {
    path: "/ops/skills",
    element: <SkillOpsPage />,
  },
  { path: "*", element: <Navigate to="/" replace /> },
];

export const appRouter = createBrowserRouter(appRoutes);
