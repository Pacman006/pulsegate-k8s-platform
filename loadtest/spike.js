import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  stages: [
    { duration: "30s", target: 15 },
    { duration: "2m", target: 35 },
    { duration: "30s", target: 0 },
  ],
};

export default function () {
  const res = http.get("http://localhost:8000/work?intensity=80000");
  check(res, { "status is 200": (r) => r.status === 200 });
  sleep(0.1);
}
