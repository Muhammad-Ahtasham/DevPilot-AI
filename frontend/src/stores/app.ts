import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

type State = {
  repositoryId: string | null;
  apiToken: string;
  setRepository: (id: string | null) => void;
  setApiToken: (token: string) => void;
};

export const useAppStore = create<State>()(
  persist(
    (set) => ({
      repositoryId: null,
      apiToken: "",
      setRepository: (repositoryId) => set({ repositoryId }),
      setApiToken: (apiToken) => set({ apiToken }),
    }),
    // Session storage: the optional API token is forgotten when the tab closes.
    { name: "devpilot", storage: createJSONStorage(() => sessionStorage), skipHydration: true },
  ),
);
