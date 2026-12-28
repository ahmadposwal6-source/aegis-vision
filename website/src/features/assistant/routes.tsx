import type { AppRoute } from "../../app/routeTypes";
import { AssistantPage } from "./pages/AssistantPage";
import { PoliciesPage } from "./pages/PoliciesPage";

// Decision D-027: Org Admin page 19 / Supervisor page 15.
export const assistantRoutes: AppRoute[] = [
  { path: "/assistant", element: <AssistantPage /> },
  { path: "/assistant/policies", element: <PoliciesPage /> },
];
