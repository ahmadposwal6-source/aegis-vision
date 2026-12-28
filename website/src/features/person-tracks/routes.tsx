import type { AppRoute } from "../../app/routeTypes";
import { PersonTracksPage } from "./pages/PersonTracksPage";

export const personTrackRoutes: AppRoute[] = [{ path: "/person-tracks", element: <PersonTracksPage /> }];
