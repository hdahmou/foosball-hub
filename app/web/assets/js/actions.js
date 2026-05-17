import { request } from "./api.js";
import { setActionCatalog } from "./state.js";

export async function loadActionTypes() {
  const data = await request("/web/action-types");
  setActionCatalog(data.action_types || []);
}
