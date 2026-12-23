import "swagger-ui-dist/swagger-ui.css";
// @ts-expect-error 형식 정보가 들어 있지 않은 묶음 파일이다
import SwaggerUI from "swagger-ui-dist/swagger-ui-es-bundle.js";
import { applyTheme } from "@/lib/theme";

// 서버의 `/api/docs`. FastAPI가 주는 문서 화면은 바깥 CDN의 스크립트를 쓰는데, 이 앱은 자기 것만 실행하게 막아 두었다.
applyTheme();
document.documentElement.classList.toggle("dark-mode", document.documentElement.dataset.theme === "dark");
SwaggerUI({ url: "/api/openapi.json", dom_id: "#root", deepLinking: true, defaultModelsExpandDepth: 0 });
