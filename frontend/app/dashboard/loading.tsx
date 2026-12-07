import { PageSkeleton } from "../components/ui/PageSkeleton";

// Scoped to list pages on purpose: a segment-level loading boundary starts
// streaming before data is fetched, which turns notFound() on detail routes
// into a soft 404 (HTTP 200). Detail routes render without one.
export default PageSkeleton;
