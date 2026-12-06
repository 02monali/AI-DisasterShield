import axios from "axios";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export async function apiRequest(getToken, method, path, data, config = {}) {
  const token = await getToken();
  return axios({
    method,
    url: `${API}${path}`,
    data,
    ...config,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(config.headers || {}),
    },
  });
}

export function messageFromError(error) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => item?.msg || String(item)).join(" • ");
  }
  if (detail && typeof detail === "object") return detail.message || JSON.stringify(detail);
  return error?.message || "Something went wrong";
}