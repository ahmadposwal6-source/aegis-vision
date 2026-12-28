import type { AppRoute } from "../../app/routeTypes";
import { PersonTracksPage } from "./pages/PersonTracksPage";
import { TrackPathPage } from "./pages/TrackPathPage";

export const personTrackRoutes: AppRoute[] = [
  { path: "/person-tracks", element: <PersonTracksPage /> },
  { path: "/person-tracks/:id", element: <TrackPathPage /> },
];
