import { createFetchCache } from '@/lib/cached-fetch';

/** The desk report's session cache, shared by the Big Picture screen and the game cards that show its per-game parts. */
export const BIG_PICTURE_CACHE = createFetchCache<BigPictureResponse>();
