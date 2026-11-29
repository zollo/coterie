import { useOutletContext } from "react-router-dom";
import type { Party, PublicConfig } from "../../types";

export interface PartyCtx {
  party: Party;
  config: PublicConfig;
  reload: () => Promise<void>;
  isLeader: boolean;
  isGuest: boolean;
}

export function useParty(): PartyCtx {
  return useOutletContext<PartyCtx>();
}

export const base = (partyId: string) => `/api/parties/${partyId}`;
