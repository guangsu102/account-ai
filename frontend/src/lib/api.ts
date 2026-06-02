import axios from "axios";

const baseURL = import.meta.env.BASE_URL || "/";

const apiClient = axios.create({
  baseURL,
  timeout: 15_000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use(
  (config) => {
    const apiKey = localStorage.getItem("api_key");

    if (apiKey) {
      config.headers["X-Api-Key"] = apiKey;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("api_key");
    }
    return Promise.reject(error);
  }
);

export default apiClient;
