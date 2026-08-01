import { Navigate, createBrowserRouter, type RouteObject } from "react-router-dom";

import { AgentHomePage } from "../pages/AgentHomePage";
import { FetchAgentPage } from "../pages/FetchAgentPage";
import { RunTracePage } from "../pages/RunTracePage";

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
  { path: "*", element: <Navigate to="/" replace /> },
];

export const appRouter = createBrowserRouter(appRoutes);
