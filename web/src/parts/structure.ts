/** 구조 화면의 글. 코드를 고치면 여기도 함께 고친다. 그래프의 모양은 서버가 돌리는 것을 그대로 받아 그리므로 적지 않는다. */

import {
  Activity,
  Bot,
  Boxes,
  BrainCircuit,
  Cable,
  ClipboardCheck,
  Cpu,
  Database,
  FileCheck2,
  FileStack,
  Hand,
  Layers,
  LibraryBig,
  type LucideIcon,
  MessageCircleQuestionMark,
  MonitorSmartphone,
  PackageOpen,
  PenLine,
  Play,
  Save,
  ScanSearch,
  Server,
  ShieldCheck,
  Split,
  SquareTerminal,
  Waypoints,
  Workflow,
  Wrench,
} from "lucide-react";

export interface Part {
  icon: LucideIcon;
  /** 기술 이름 */
  name: string;
  /** 상자 안의 한 줄 */
  role: string;
  /** 버전을 찾을 이름(`GraphShape.versions`) */
  version?: string;
  what: string;
  why: string;
  how: string[];
  limits?: string;
  code: string[];
}

export type Tint = "teal" | "blue" | "violet" | "orange" | "pink" | "green";

export interface Band {
  name: string;
  tint: Tint;
  parts: string[];
  /** 다음 층으로 넘어가는 방법 */
  next?: string;
}

export const BANDS: Band[] = [
  { name: "들어오는 곳", tint: "teal", parts: ["react", "mcp-client"], next: "HTTP · SSE · MCP" },
  { name: "서버", tint: "blue", parts: ["fastapi", "guard"], next: "작업 만들기 · 답하기 · 멈추기" },
  {
    name: "실행 관리",
    tint: "violet",
    parts: ["manager", "approvals", "events", "tracer"],
    next: "graph.astream · Command(resume)",
  },
  { name: "흐름", tint: "orange", parts: ["graph", "wiki"], next: "create_agent" },
  { name: "에이전트", tint: "pink", parts: ["agents", "middleware", "tools", "mcp-tools"], next: "BaseChatModel · SQL" },
  { name: "모델과 저장소", tint: "green", parts: ["claude-code", "models", "postgres", "knowledge"] },
];

export const PARTS: Record<string, Part> = {
  react: {
    icon: MonitorSmartphone,
    name: "React",
    role: "작업을 맡기고 지켜보고 답하는 화면",
    what: "작업을 맡기고, 계획을 고치고, 진행을 실시간으로 보고, 승인과 질문에 답하는 화면입니다. TypeScript로 썼습니다.",
    why: "서버에 저장된 값과 실시간으로 바뀌는 값은 다루는 법이 다릅니다. 목록과 설정은 TanStack Query가 받아 두고, 작업의 진행은 사건을 차례대로 합치는 순수 함수 하나가 만듭니다. 화면의 상태가 사건 기록만으로 정해지므로, 진행 중인 작업을 새로 열어도 처음부터 본 것과 같은 화면이 나옵니다.",
    how: [
      "작업을 열면 요약을 먼저 받아 그리고, 사건은 번호 순서대로 이어 받습니다. 글자는 40ms 동안 모아 한 번에 반영합니다.",
      "총괄이 계획을 쓰는 동안 서버가 덜 끝난 JSON을 읽어 보내고, 화면은 지금까지 나온 단계로 그래프를 미리 그립니다.",
      "브라우저는 한 주소에 연결을 6개까지만 엽니다. 그래서 여러 탭 가운데 하나만 전체 소식을 듣고 나머지에 나눠 줍니다(Web Locks, BroadcastChannel).",
      "에이전트가 만든 HTML은 sandbox를 건 iframe에서 열어 이 앱의 주소와 쿠키에 닿지 못합니다.",
    ],
    code: ["web/src/run/reducer.ts", "web/src/run/stream.ts", "web/src/run/graph.tsx"],
  },
  "mcp-client": {
    icon: Cable,
    name: "MCP 클라이언트",
    role: "Claude Code 같은 다른 AI가 일을 맡기는 길",
    version: "fastmcp",
    what: "다른 AI 도구가 바톤에 일을 통째로 맡기고 결과를 받아 갑니다. 도구는 run_task, get_task, list_tasks, search_knowledge, read_wiki 다섯 가지입니다.",
    why: "MCP는 여러 AI 도구가 함께 쓰는 표준이라 도구마다 연결 코드를 따로 만들지 않아도 됩니다.",
    how: [
      "FastMCP로 만든 서버를 FastAPI와 같은 주소의 /mcp에 얹었습니다(Streamable HTTP).",
      "run_task는 정한 시간까지 기다렸다가, 그때까지 끝나지 않으면 지금 상태와 작업 화면의 주소를 돌려줍니다.",
      "계획 확인은 건너뛰지만 위험한 일은 그대로 묻습니다. 답은 이 화면에서만 할 수 있어서, 일을 맡긴 AI가 스스로 허락할 수 없습니다.",
    ],
    code: ["server/src/baton/mcp_server.py"],
  },
  fastapi: {
    icon: Server,
    name: "FastAPI",
    role: "REST API와 실시간 전송(SSE)",
    version: "fastapi",
    what: "API, 실시간 사건, MCP 서버, 빌드한 화면을 한 주소에서 엽니다.",
    why: "LangGraph의 비동기 실행과 같은 이벤트 루프에서 돌고, Pydantic 모델 하나로 입력 검사와 API 문서를 함께 얻습니다. 실시간 전송은 WebSocket 대신 SSE를 골랐습니다. 서버에서 화면으로만 흐르면 되고, 끊겼을 때 마지막 번호부터 다시 받기가 쉽기 때문입니다. 사용자의 행동은 보통의 POST로 받습니다.",
    how: [
      "GET /api/runs/{id}/events?after=번호 로 그 뒤의 사건을 빠짐없이 한 번씩만 보냅니다.",
      "우리 코드의 오류(없는 작업, 지금은 할 수 없는 일, 실행할 수 없는 계획)는 한곳에서 HTTP 상태로 바꿉니다.",
      "/api/docs에서 모든 API를 보고 바로 불러 볼 수 있습니다.",
    ],
    code: ["server/src/baton/app.py", "server/src/baton/api/runs.py"],
  },
  guard: {
    icon: ShieldCheck,
    name: "접근 제한",
    role: "Host · Origin 검사, 접속 키, CSP",
    what: "이 앱은 PC에서 명령을 실행할 수 있습니다. 그래서 이 앱의 화면이 아닌 곳에서 온 요청을 막습니다.",
    why: "내 PC에서만 열린 서버도 안전하지 않습니다. 열어 둔 다른 웹 사이트가 몰래 요청을 보내거나(CSRF), 자기 도메인을 127.0.0.1로 돌려 답을 읽어 갈 수 있습니다(DNS rebinding).",
    how: [
      "Host는 아는 이름만(아니면 421), Origin은 이 앱 자신만(아니면 403) 받습니다.",
      "다른 컴퓨터에 열려면 접속 키를 정해야 합니다. 없으면 서버가 켜지지 않습니다. 쿠키에는 키가 아니라 HMAC 값을 넣습니다.",
      "에이전트가 여는 웹 주소는 IP로 바꿔 내부망인지 확인하고, 확인한 그 IP로 접속합니다(SSRF 방지). 다른 곳으로 넘기는 응답도 매번 다시 확인합니다.",
      "에이전트가 실행하는 명령에는 키와 비밀번호로 보이는 환경변수를 빼고 줍니다.",
    ],
    code: ["server/src/baton/app.py", "server/src/baton/guard/net.py", "server/src/baton/procs.py"],
  },
  manager: {
    icon: Play,
    name: "실행 관리자",
    role: "시작, 멈춤, 이어 하기, 갈라 내기, 복구",
    what: "작업의 일생을 맡습니다. asyncio 태스크 하나가 작업 하나를 돌립니다.",
    why: "무엇을 할 차례인지 메모리에 기억하지 않고 언제나 DB와 체크포인트를 보고 정합니다. 그래서 처음 시작할 때, 승인을 받고 깨어날 때, 서버가 죽었다 살아났을 때가 모두 같은 코드를 지나고, 드물게 일어나는 복구만을 위한 코드가 따로 없습니다.",
    how: [
      "일시 정지는 LangGraph의 RunControl로 합니다. 하던 모델 호출이나 도구까지만 마치고 체크포인트를 남긴 뒤 멈춥니다.",
      "서버를 끌 때도 같은 방법으로 멈추고, 다시 켜면 끝나지 않은 작업을 찾아 이어서 합니다.",
      "지난 체크포인트에서 새 작업을 갈라 낼 수 있습니다. 상태를 새 스레드로 옮기고 작업 폴더를 복사합니다.",
      "동시에 도는 작업 수를 세마포어로 제한합니다. 승인을 기다리며 내려놓은 작업은 자리를 차지하지 않습니다.",
    ],
    limits:
      "Celery나 Redis 같은 작업 큐를 두지 않아 설치가 간단한 대신, 서버 프로세스는 하나여야 합니다. 여러 대로 늘리려면 작업을 나눠 갖는 잠금이 필요합니다.",
    code: ["server/src/baton/runtime/manager.py"],
  },
  approvals: {
    icon: Hand,
    name: "사람의 승인",
    role: "LangGraph interrupt로 멈추고 이어 하기",
    version: "langgraph",
    what: "계획 확인, 위험한 명령과 외부 도구, 에이전트의 질문, 예산 초과. 사람이 정해야 하는 네 가지를 한 방법으로 다룹니다.",
    why: "LangGraph는 같은 물결(superstep)의 노드가 모두 끝나야 다음으로 넘어갑니다. 나란히 도는 단계 하나가 곧바로 interrupt()로 멈추면, 사용자가 바로 허락해도 다른 단계가 끝날 때까지 움직이지 못합니다. 그래서 다른 단계가 일하는 동안에는 자리에서 기다리고, 모두 멈췄을 때만 interrupt()로 그래프를 내려놓습니다.",
    how: [
      "DB의 한 줄이 기준입니다. 작업과 키(도구 호출 번호 등)가 같으면 같은 요청이라, 노드가 처음부터 다시 돌아도 두 번 묻지 않습니다.",
      "내려놓은 작업은 서버를 껐다 켜도, 며칠 뒤에 답해도 Command(resume)로 멈춘 곳에서 이어집니다.",
      "명령은 내용을 보고 판단합니다. && 나 | 로 이어 붙인 명령은 나눠서 하나씩 봅니다. 작업 폴더 안에서 읽거나 옮겨 적기만 하면 묻지 않고, 한꺼번에 지우거나 바깥에 공개하는 명령은 '알아서 하기'에서도 묻습니다.",
      "'이 작업에서 계속 허락'은 프로그램 이름으로 기억합니다. 셸이 어떻게 읽을지 겉만 보고는 모르는 명령은 허락한 프로그램이어도 다시 묻습니다.",
    ],
    limits:
      "LangChain의 HumanInTheLoopMiddleware는 도구 이름마다 물을지 정하고 곧바로 멈춥니다. 명령의 내용으로 판단하고 다른 단계를 세우지 않으려고 직접 만들었습니다. 명령 판단은 규칙이라 모든 위험을 알아보지는 못합니다.",
    code: ["server/src/baton/runtime/approvals.py", "server/src/baton/runtime/gate.py", "server/src/baton/domain/policy.py"],
  },
  events: {
    icon: Activity,
    name: "사건 기록",
    role: "번호를 붙여 쌓고 실시간으로 보내기",
    what: "단계 시작, 도구 사용, 확인 결과, 승인 같은 모든 일을 번호가 붙은 사건으로 남기고 화면에 보냅니다.",
    why: "화면이 끊겼다 이어져도 빠지거나 겹치면 안 됩니다. 사건마다 번호가 있으면 '몇 번 뒤부터' 한마디로 맞춰집니다. 구독하는 순간의 번호까지는 DB에서 읽고, 그다음은 메모리로 받습니다.",
    how: [
      "사건을 쌓는 일과 목록에 쓰는 요약표(runs, turns, steps)를 고치는 일을 한 트랜잭션으로 묶어 둘이 어긋나지 않습니다.",
      "쓰는 중인 글자, 생각한 토큰 수, 만들어지는 계획은 저장하지 않고 보내기만 합니다. 중간에 들어온 화면에는 지금까지 쓴 글을 한 번에 줍니다.",
      "받는 쪽이 너무 느리면 연결을 끊습니다. 다시 연결하면 놓친 것부터 DB에서 받습니다.",
    ],
    limits: "작업의 상태가 체크포인트와 사건 두 곳에 있습니다. 실행은 체크포인트만 믿고, 사건은 보여 주는 데만 씁니다.",
    code: ["server/src/baton/runtime/recorder.py", "server/src/baton/runtime/bus.py"],
  },
  tracer: {
    icon: ScanSearch,
    name: "추적과 평가",
    role: "LangChain 콜백으로 토큰, 비용, 시간 기록",
    version: "langchain-core",
    what: "모델을 부를 때마다 토큰, 캐시, 환산 비용, 첫 글자까지 걸린 시간, 주고받은 내용을 남깁니다. 같은 문제를 설정을 바꿔 가며 풀게 하는 평가도 있습니다.",
    why: "무엇이 느리고 비싼지, 지시를 바꾼 뒤 나아졌는지 나빠졌는지는 숫자로 봐야 압니다. 콜백으로 만들어서 에이전트, 결과 확인, 대화 요약 어디에서 부르든 빠지지 않습니다.",
    how: [
      "대화는 부를 때마다 처음부터 다시 보냅니다. 그대로 남기면 같은 글이 수십 번 쌓이므로 새로 붙은 메시지만 저장합니다.",
      "단가를 모르는 모델은 0원으로 세지 않고 모른다고 표시합니다.",
      ".env에서 켜면 LangSmith에도 같은 기록이 남습니다. 그때 나가는 기록은 언제나 개인정보를 가립니다.",
      "평가는 글자, 정규식, 파일처럼 코드로 볼 수 있는 기준을 먼저 쓰고, 그것으로 안 되는 것만 검토 모델이 채점합니다. 답이 매번 달라서 여러 번 풀게 하고 통과율로 비교합니다.",
    ],
    code: ["server/src/baton/runtime/tracer.py", "server/src/baton/evals/runner.py", "server/src/baton/llm/pricing.py"],
  },
  graph: {
    icon: Workflow,
    name: "LangGraph StateGraph",
    role: "계획하고, 확인받고, 나란히 하고, 검토하고, 보고하는 순서",
    version: "langgraph",
    what: "작업 하나가 LangGraph 스레드 하나입니다. 계획, 승인, 병렬 실행, 되돌아가기를 상태와 노드, 조건부 선으로 적었습니다.",
    why: "모델이 매번 다음에 누구에게 맡길지 고르게 하면(supervisor 방식) 같은 요청도 흐름이 달라지고 검사하기 어렵습니다. 그래서 판단이 필요한 계획과 검토만 모델이 하고, 순서와 되돌아가는 횟수는 그래프가 정합니다. 어디로 갈 수 있는지가 코드에 그대로 드러납니다.",
    how: [
      "총괄이 의존 관계가 있는 단계들을 내놓으면 코드가 먼저 검사합니다(없는 팀원, 서로 기다리는 고리, 같은 파일을 동시에 쓰는 단계). 문제가 있으면 그 말을 그대로 보여 주고 다시 세우게 합니다.",
      "dispatch가 시작할 수 있는 단계를 모두 Send로 한꺼번에 띄웁니다. 동시에 도는 수는 max_concurrency로 제한합니다.",
      "단계 하나는 하위 그래프(work, verify)입니다. 확인에서 떨어지면 하던 대화에 이어서 고칩니다.",
      "나란히 끝난 단계들이 자기 것만 돌려주어도 서로 지우지 않게, 단계별로 합치는 리듀서를 씁니다.",
      "체크포인트를 저장한 뒤에 다음으로 넘어갑니다(durability=sync). 서버가 갑자기 꺼져도 끝난 단계는 다시 하지 않습니다.",
    ],
    limits:
      "물결 단위로 움직여서, 같은 물결의 느린 단계가 끝나야 다음 물결이 시작됩니다. 단계마다 따로 출발시키는 스케줄러보다 늦을 수 있지만, 체크포인트와 이어 하기가 단순해집니다.",
    code: ["server/src/baton/graph/build.py", "server/src/baton/graph/lead.py", "server/src/baton/graph/step.py"],
  },
  wiki: {
    icon: LibraryBig,
    name: "LLM 위키",
    role: "문서를 읽어 근거가 달린 글로 정리하고, 물으면 답하기",
    version: "langgraph",
    what: "모델이 등록한 문서를 읽고 주제별 글로 써서 서로 이어 둡니다. 새 문서가 들어오면 이미 있는 글을 고칩니다. 지식 화면에서 바로 물으면 위키 글과 원문에서 찾아 근거를 달아 답합니다.",
    why: "RAG는 물을 때마다 조각을 새로 찾으므로 여러 문서에 흩어진 내용을 한 번에 답하기 어렵고, 한 번 알아낸 것도 남지 않습니다. 위키는 읽은 것을 정리해 쌓아 둡니다. 거꾸로 숫자 하나, 조건 하나는 원문이 더 정확합니다. 그래서 묻는 말에는 둘을 함께 찾아 건넵니다.",
    how: [
      "위키로 정리하기와 지식에 묻기도 LangGraph 그래프이고, 작업과 같은 실행 관리자가 돌립니다. 멈추기, 이어 하기, 호출 기록, 비용, 개인정보 가리기를 따로 만들지 않았습니다.",
      "문장 끝의 번호는 어느 문서의 어느 조각에서 왔는지를 가리킵니다. 번호와 글 사이의 링크는 모델이 쓸 때마다 코드가 확인하고, 틀리면 무엇이 틀렸는지 알려 주고 다시 쓰게 합니다.",
      "사람이 고친 글은 덮어쓰지 않습니다. 모델이 쓴 것은 제안으로 두고, 사람이 견줘 보고 받아들이거나 버립니다. 앞 판에 있던 근거가 빠진 글도 제안으로 둡니다. 지난 판은 모두 남아 되돌릴 수 있습니다.",
      "문서끼리 말이 다르면 한쪽을 고르지 않고 둘 다 적습니다. 화면의 '살펴볼 것'이 그런 글과 남은 제안, 지워진 근거, 끊긴 링크, 홀로 떨어진 글을 모아 보여 줍니다.",
    ],
    limits:
      "문서 하나를 정리하는 데 모델을 보통 대여섯 번 부릅니다. 번호가 있는지는 코드로 확인하지만, 그 조각이 정말 그 문장을 뒷받침하는지는 사람이 눌러 봐야 합니다.",
    code: ["server/src/baton/graph/wiki.py", "server/src/baton/graph/ask.py", "server/src/baton/knowledge/wiki.py"],
  },
  agents: {
    icon: Bot,
    name: "create_agent",
    role: "총괄, 조사, 개발, 분석, 문서, 검토",
    version: "langchain",
    what: "모든 에이전트를 LangChain의 create_agent 한곳에서 만듭니다. 역할의 차이는 지시, 도구, 모델뿐이고 화면에서 고칠 수 있습니다.",
    why: "모델을 부르는 길이 하나라서 예산, 개인정보, 승인, 기록을 빠져나가는 호출이 없습니다.",
    how: [
      "계획, 결과 확인, 검토, 채점은 Pydantic 모델로 정해진 형식의 답을 받습니다(ProviderStrategy).",
      "바뀌지 않는 말은 시스템 프롬프트에, 작업마다 다른 말은 사용자 메시지에 둡니다. 앞부분이 같아야 프롬프트 캐시가 맞습니다.",
      "바로 앞 단계의 결과는 통째로, 나머지는 줄여서 넘깁니다. 큰 결과물은 내용 대신 파일 경로로 주고받습니다.",
      "결과 확인과 요약처럼 가벼운 일은 가벼운 모델이 합니다. 같은 회사의 모델일 때만 그렇게 해서, 로컬 모델로 돌리는 작업의 내용이 밖으로 나가지 않습니다.",
    ],
    code: ["server/src/baton/graph/agents.py", "server/src/baton/graph/prompts.py", "server/src/baton/domain/roles.py"],
  },
  middleware: {
    icon: Layers,
    name: "AgentMiddleware",
    role: "예산, 개인정보, 승인, 재시도, 요약",
    version: "langchain",
    what: "모델과 도구를 부르기 앞뒤에 끼어드는 층입니다. 모든 에이전트가 같은 층을 같은 순서로 지납니다.",
    why: "예산이나 개인정보 처리를 노드마다 적으면 언젠가 빠뜨립니다. 미들웨어에 두면 새 에이전트를 만들어도 저절로 걸립니다.",
    how: [
      "바깥에서 안쪽으로: 호출 횟수 제한, 대화 요약, 예산, 개인정보, 승인, 진행 기록, 대체 모델, 거절 처리, 재시도, 웹 도구, 프롬프트 캐시, 도구 오류.",
      "순서에 이유가 있습니다. 사람을 기다리며 멈추는 신호도 예외라서 재시도보다 바깥에 두고, 모델에 따라 달라지는 웹 도구와 캐시는 대체 모델보다 안쪽에 둡니다.",
      "개인정보는 상태에 원래대로 두고 모델로 나갈 때만 [PHONE_1] 같은 표식으로 바꿉니다. 작업 폴더에 쓸 때는 되돌리고, 명령과 바깥 도구에는 표식을 그대로 넘깁니다.",
      "예산, 개인정보, 승인, 진행 기록, 웹 도구는 직접 만들었고 나머지는 LangChain의 것을 씁니다.",
    ],
    code: ["server/src/baton/graph/middleware/__init__.py", "server/src/baton/graph/middleware/privacy.py"],
  },
  tools: {
    icon: Wrench,
    name: "도구",
    role: "파일, 명령, 웹, 지식, 질문, 기억",
    version: "langchain-core",
    what: "에이전트가 실제로 일하는 손입니다. 에이전트마다 쓸 수 있는 묶음을 따로 정합니다.",
    why: "작업마다 폴더를 따로 두어 서로의 파일을 건드리지 않고, 끝난 뒤에는 폴더째 열어 보거나 지울 수 있습니다.",
    how: [
      "파일은 작업 폴더 안에서만 다룹니다. 바로 가기를 따라간 실제 위치로 판단하고, .env나 개인 키 파일은 열지 않습니다.",
      "명령은 시간을 넘기면 자손 프로세스까지 끝내고, 서버가 죽으면 운영체제가 함께 끝냅니다(Windows Job Object). 명령이 만들거나 바꾼 파일도 찾아 기록에 남깁니다.",
      "웹 검색은 모델 회사가 제공하는 것을 쓰고, 페이지 읽기를 제공하지 않는 모델에는 직접 만든 도구를 붙입니다.",
      "기억은 LangGraph Store에 남아 다음 작업의 계획에도 들어갑니다.",
    ],
    limits: "명령을 컨테이너로 격리하지 않습니다. 이 PC의 권한으로 실행되므로 처음 설정은 명령마다 허락을 받습니다.",
    code: ["server/src/baton/tools/files.py", "server/src/baton/tools/command.py", "server/src/baton/workspace.py"],
  },
  "mcp-tools": {
    icon: PackageOpen,
    name: "langchain.mcp",
    role: "외부 MCP 서버의 도구 가져오기",
    version: "langchain",
    what: "Notion, GitHub, 사내 시스템처럼 MCP 서버가 있는 도구를 에이전트에게 줍니다. 에이전트 화면에서 연결합니다.",
    why: "도구마다 연동 코드를 짜지 않고, 이미 있는 MCP 서버를 그대로 씁니다.",
    how: [
      "서버마다 연결을 하나 열어 모든 작업이 함께 씁니다. 도구 이름 앞에 서버 이름을 붙여 겹치지 않게 합니다.",
      "무엇을 하는 도구인지 이 앱은 모릅니다. 그래서 서버마다 믿는 정도(쓸 때마다 묻기, 바꾸는 일만 묻기, 묻지 않기)를 정합니다.",
      "키는 ${이름}으로 적고 연결할 때 환경변수에서 채웁니다. DB와 화면에는 이름만 남습니다.",
    ],
    code: ["server/src/baton/tools/mcp.py", "server/src/baton/api/mcp.py"],
  },
  "claude-code": {
    icon: SquareTerminal,
    name: "구독 CLI",
    role: "Claude Code · Codex · Antigravity",
    what: "이 PC에 로그인된 Claude Code, Codex(ChatGPT), Antigravity CLI를 감싼 LangChain 채팅 모델 셋입니다. API 키 없이 구독으로 씁니다.",
    why: "BaseChatModel 규약을 그대로 지켜서 스트리밍, 도구 호출, 구조화 출력, 사용량 집계가 다른 모델과 똑같이 동작합니다. 그래프와 미들웨어는 어떤 모델인지 모릅니다.",
    how: [
      "이 앱의 도구를 CLI에 알려 줍니다(Claude Code와 Antigravity는 로컬 MCP 서버로, Codex는 JSON-RPC로). CLI가 도구를 부르면 실행하지 않고 붙잡아 둡니다. LangGraph가 승인과 기록을 거쳐 실행한 결과를 돌려주면 그때 CLI에 답합니다.",
      "LangChain은 부를 때마다 대화 전체를 보내고, CLI는 대화를 기억합니다. 대화 내용의 지문(SHA-256)으로 그 대화를 이미 아는 세션을 찾아 새 입력만 줍니다. 그래서 프롬프트 캐시가 맞습니다.",
      "아는 세션이 없으면(서버를 껐다 켠 뒤) 대화 기록을 글로 옮겨 새로 시작합니다.",
      "CLI의 오류를 LangChain의 오류로 나눠, 잠깐 뒤에 다시 할 것과 바로 멈출 것(로그인, 한도)을 가립니다.",
    ],
    limits:
      "CLI의 입출력 형식이 바뀌면 고쳐야 합니다. Antigravity는 도구를 하나씩만 부르고 그림을 받지 못합니다. 자기 PC에서 혼자 쓰는 용도이고, 여러 사람에게 제공하려면 API 키로 바꿔야 합니다.",
    code: [
      "server/src/baton/llm/cli/chat.py",
      "server/src/baton/llm/cli/pool.py",
      "server/src/baton/llm/cli/claude.py",
      "server/src/baton/llm/cli/codex.py",
      "server/src/baton/llm/cli/antigravity.py",
    ],
  },
  models: {
    icon: Cpu,
    name: "init_chat_model",
    role: "Anthropic, OpenAI, Gemini, Strata, Ollama",
    version: "langchain",
    what: "'제공자:모델' 이름 하나로 어떤 모델이든 고릅니다. 작업마다, 에이전트마다 다른 모델을 쓸 수 있습니다.",
    why: "모델은 자주 바뀌고 가격과 성격이 다릅니다. 코드를 고치지 않고 바꿔 보고, 평가로 비교할 수 있어야 합니다.",
    how: [
      "생각하는 정도는 모델마다 받는 단계와 기본값이 다릅니다. 제공자에게서 읽어 화면에는 있는 단계만 보여 주고, 없는 단계로 부르게 되면 가장 가까운 단계로 맞춥니다. 가벼운 일을 할 때와 다른 모델을 대신할 때의 정도는 따로 고릅니다.",
      "Strata의 로컬 모델은 OpenAI의 Responses API로 부릅니다. 도구를 쓰는 동안 앞의 생각을 잊지 않게 하려는 것입니다. 로컬 모델로 하는 작업은 대체 모델도 로컬에서만 고릅니다.",
      "재시도는 미들웨어 한곳에서만 합니다. SDK까지 다시 하면 횟수가 곱으로 늘어나므로 꺼 두었습니다.",
      "모델 쪽이 실패했을 때만 대체 모델로 넘어갑니다. 우리 코드의 오류는 다른 모델로도 똑같이 나기 때문입니다.",
      "로그인, 한도, 연결 문제는 단계의 실패로 치지 않고 작업을 멈춰 둡니다. 풀린 뒤 이어서 하면 그 단계부터 계속합니다.",
    ],
    code: ["server/src/baton/llm/registry.py", "server/src/baton/domain/effort.py", "server/src/baton/llm/strata.py"],
  },
  postgres: {
    icon: Database,
    name: "PostgreSQL",
    role: "체크포인트, 기억, 사건, 기록을 한곳에",
    version: "postgresql",
    what: "LangGraph의 체크포인트와 Store, 사건, 모델 호출 기록, 문서, 위키, 평가 결과를 전용 스키마 하나에 담습니다.",
    why: "되살리는 데 필요한 것이 한곳에 있어야 백업이 간단하고 트랜잭션으로 묶을 수 있습니다. Redis나 별도의 벡터 DB를 설치하지 않아도 됩니다.",
    how: [
      "LangGraph의 표는 공식 패키지(langgraph-checkpoint-postgres)가 만들고 관리합니다.",
      "이 앱의 표는 번호가 붙은 SQL 파일로 한 번씩만 적용합니다. 이미 적용한 파일이 바뀌면 멈춰서 알려 줍니다.",
      "체크포인트에서 되살려도 되는 타입을 목록으로 정해 두어, 모르는 타입은 되살리지 않습니다.",
      "승인은 부분 색인(status = 'pending')으로, 사건은 (작업, 번호) 기본 키로 바로 찾습니다.",
    ],
    code: ["server/src/baton/db/migrations/0001_init.sql", "server/src/baton/db/migrate.py"],
  },
  knowledge: {
    icon: LibraryBig,
    name: "BM25 + pgvector",
    role: "한국어 문서 검색(RAG)",
    version: "kiwipiepy",
    what: "등록한 문서를 조각으로 나눠 두고, 에이전트의 물음에 맞는 조각만 찾아 줍니다. LangChain의 BaseRetriever로 감쌌습니다.",
    why: "한국어는 조사와 어미가 붙어서 '검색했습니다'와 '검색하는'이 다른 낱말이 됩니다. PostgreSQL의 전문 검색에는 한국어 사전이 없어서, Kiwi 형태소 분석으로 낱말을 뽑고 BM25 점수를 SQL로 직접 계산합니다. 임베딩 모델이 없어도 동작합니다.",
    how: [
      "마크다운은 제목 단위로 먼저 나누고, 긴 것만 문단과 문장에서 다시 나눕니다. 조각마다 제목의 경로를 함께 둡니다.",
      "임베딩을 켜면 pgvector의 거리 순위를 더해 두 순위를 RRF로 합칩니다. 점수의 크기가 다른 두 방법을 순위만으로 섞습니다. 흔한 낱말만 겹친 조각과 뜻이 너무 먼 조각은 합치기 전에 뺍니다.",
      "임베딩 모델 bge-m3는 ONNX Runtime으로 서버 안에서 CPU로 돌립니다. 그래픽카드 메모리는 로컬 채팅 모델에 남겨 둡니다. 문서를 등록하면 낱말로는 바로 찾을 수 있고, 임베딩은 뒤에서 채웁니다.",
      "찾은 조각에는 번호를 붙여 건네고, 답에 달린 번호를 누르면 그 문서의 그 자리가 열립니다.",
      "작업을 하는 에이전트는 처음에 문서와 위키 글의 제목만 봅니다. 내용은 필요할 때 search_knowledge와 read_wiki로 읽습니다.",
    ],
    limits:
      "임베딩 모델을 바꿔도 되게 벡터의 차원을 정하지 않아서 색인 없이 모두 비교합니다. 문서가 아주 많아지면 차원을 고정하고 HNSW 색인을 더해야 합니다.",
    code: ["server/src/baton/knowledge/service.py", "server/src/baton/llm/bge.py", "server/src/baton/knowledge/text.py"],
  },
};

/** 그래프의 노드. 서버가 알려 준 노드 가운데 여기에 있는 것은 누르면 설명이 나온다. */
export const NODES: Record<string, Part> = {
  prepare: {
    icon: Boxes,
    name: "prepare",
    role: "준비",
    what: "모든 에이전트가 함께 볼 배경을 모읍니다. 오늘 날짜, 이 PC에서 쓸 수 있는 프로그램, 기억해 둔 것, 작업 폴더의 파일, 등록한 문서와 위키 글의 제목입니다. 모델을 부르지 않습니다.",
    why: "에이전트마다 같은 것을 도구로 다시 찾으면 느리고 비쌉니다. 짧은 것만 한 번 모아 모두에게 줍니다.",
    how: ["이어서 보낸 요청이면 앞의 대화와 단계 결과는 두고, 계획과 검토 횟수처럼 이번 요청에만 쓰는 값을 비웁니다."],
    code: ["server/src/baton/graph/lead.py"],
  },
  plan: {
    icon: Waypoints,
    name: "plan",
    role: "계획",
    what: "총괄이 바로 답하거나 단계로 나눈 계획을 내놓습니다. 바로 답하면 여기서 끝납니다.",
    why: "간단한 질문에 팀을 움직이면 느립니다. 답의 형식(LeadReply) 하나에 '바로 답하기'와 '계획'을 함께 두어 모델 호출 한 번으로 갈립니다.",
    how: [
      "코드가 계획을 검사합니다. 없는 팀원이나 단계, 서로 기다리는 고리, 작업 폴더 밖의 경로, 동시에 같은 파일을 쓰는 단계, 12개를 넘는 단계를 찾습니다.",
      "문제를 모델에게 그대로 보여 주고 다시 세우게 합니다. 세 번 안에 안 되면 작업을 멈춥니다.",
    ],
    code: ["server/src/baton/graph/lead.py", "server/src/baton/domain/plan.py"],
  },
  confirm: {
    icon: Hand,
    name: "confirm",
    role: "확인",
    what: "사용자가 계획을 보고 승인하거나, 단계를 고치거나, 이유를 적어 돌려보냅니다.",
    why: "잘못 이해한 채로 여러 단계를 돌리면 시간과 돈이 가장 많이 샙니다. 가장 싸게 바로잡을 수 있는 때가 시작하기 직전입니다.",
    how: [
      "interrupt()로 멈춰 체크포인트에 남습니다. 돌려보내면 그 이유를 들고 plan으로 돌아갑니다.",
      "확인 방식을 '위험한 일만 확인'이나 '알아서 하기'로 고르면 그대로 지나갑니다.",
    ],
    code: ["server/src/baton/graph/lead.py", "server/src/baton/runtime/approvals.py"],
  },
  dispatch: {
    icon: Split,
    name: "dispatch",
    role: "나눠 주기",
    what: "앞 단계가 모두 끝난 단계를 찾아 한꺼번에 띄웁니다. 더 할 단계가 없으면 검토로 갑니다.",
    why: "단계의 수와 모양은 실행할 때 정해집니다. LangGraph의 Send는 노드를 원하는 수만큼, 저마다 다른 입력으로 띄울 수 있습니다.",
    how: [
      "앞 단계가 실패한 단계와 거기에 딸린 단계는 건너뜁니다. 상관없는 단계는 계속합니다.",
      "단계마다 맡은 일, 전체 계획, 먼저 끝난 단계의 결과만 넘깁니다. 다른 단계의 대화는 넘기지 않습니다.",
    ],
    code: ["server/src/baton/graph/build.py", "server/src/baton/domain/plan.py"],
  },
  "step:work": {
    icon: BrainCircuit,
    name: "work",
    role: "맡은 일 하기",
    what: "맡은 팀원이 도구를 쓰며 단계 하나를 끝까지 합니다.",
    why: "단계를 하위 그래프로 만들어 나란히 도는 단계마다 대화와 시도 횟수가 따로 있습니다.",
    how: [
      "확인에서 돌아왔으면 새로 시작하지 않고, 하던 대화에 고칠 점을 이어 붙입니다.",
      "단계 하나의 실패는 그 단계만 실패로 남깁니다. 로그인, 한도, 연결처럼 다른 단계도 똑같이 실패할 문제면 작업 전체를 멈춰 둡니다.",
    ],
    code: ["server/src/baton/graph/step.py", "server/src/baton/graph/agents.py"],
  },
  "step:verify": {
    icon: ScanSearch,
    name: "verify",
    role: "결과 확인",
    what: "했다는 말이 아니라 결과를 봅니다. 부족하면 고칠 점을 적어 work로 돌려보냅니다. 세 번까지입니다.",
    why: "모델은 하지 않은 일을 했다고 할 때가 있습니다. 코드로 볼 수 있는 것은 코드로 보고, 나머지만 모델에게 묻습니다.",
    how: [
      "만들기로 한 파일이 있는지, 비어 있지 않은지, JSON과 Python이면 문법이 맞는지 코드로 확인합니다.",
      "그다음 계획에 적힌 '끝나는 기준'을 가벼운 모델이 봅니다. 파일을 직접 열어 보고, 단계에서 실행한 명령의 결과도 함께 봅니다. 검토를 끈 작업에서는 코드로만 확인합니다.",
      "'확인하지 못했다'는 이유로는 돌려보내지 않습니다. 틀린 것을 직접 봤을 때만 어디가 어떻게 틀렸는지 적게 합니다.",
      "모델이 파일만 되풀이해 읽고 답하지 않으면 여덟 번에서 끊고, 도구 없이 다시 물어 답을 받습니다. 생각하는 정도를 '끄기'로 둔 작은 모델에서 볼 수 있는 일입니다.",
      "마지막 시도에서 기준에 조금 못 미친 결과는 버리지 않고, 남은 문제를 적어 검토와 보고에 넘깁니다.",
    ],
    code: ["server/src/baton/graph/step.py"],
  },
  review: {
    icon: ClipboardCheck,
    name: "review",
    role: "전체 검토",
    what: "모든 단계가 끝난 뒤 검토 에이전트가 파일을 직접 열어 보며 요청을 만족하는지 봅니다.",
    why: "단계마다 맞아도 합치면 어긋날 수 있습니다. 예를 들어 문서와 코드에 적힌 값이 서로 다른 경우입니다.",
    how: [
      "부족하면 고칠 단계를 새로 만들어 dispatch로 돌려보냅니다. 끝없이 돌지 않게 한 번만 더합니다.",
      "단계가 하나뿐이거나 검토를 껐으면 지나갑니다.",
    ],
    code: ["server/src/baton/graph/lead.py"],
  },
  report: {
    icon: FileCheck2,
    name: "report",
    role: "보고",
    what: "총괄이 결과를 정리해 사용자에게 할 답을 씁니다. 단계가 하나뿐이면 그 결과가 곧 답입니다.",
    why: "사용자는 과정을 보지 않고 이 글만 읽을 수 있습니다. 그래서 단계별 요약이 아니라 요청에 대한 답을 쓰게 합니다.",
    how: ["끝낸 단계가 하나도 없으면 보고를 꾸며 내지 않고 작업을 실패로 멈춥니다. 실패한 단계만 다시 할 수 있습니다."],
    code: ["server/src/baton/graph/lead.py"],
  },
  "wiki:pick": {
    icon: FileStack,
    name: "pick",
    role: "읽을 문서 고르기",
    what: "아직 위키에 넣지 않은 문서 하나를 꺼냅니다. 긴 문서는 24,000자쯤씩 나눠 한 부분만 꺼냅니다. 더 읽을 문서가 없으면 무엇이 바뀌었는지 적고 끝냅니다.",
    why: "차례를 상태에 담아 두지 않고 매번 DB에서 봅니다. 그래서 정리하는 동안 등록한 문서도 이어서 읽고, 멈췄다 이어 해도 다 읽은 문서를 다시 읽지 않습니다.",
    how: ["모델을 부르지 않습니다. 문서마다 어디까지 읽었는지는 documents 표에 남습니다."],
    code: ["server/src/baton/graph/wiki.py", "server/src/baton/knowledge/wiki.py"],
  },
  "wiki:plan": {
    icon: Waypoints,
    name: "plan",
    role: "쓸 글 정하기",
    what: "문서의 조각들과 이미 있는 글의 목록을 보고, 고칠 글과 새로 쓸 글을 정합니다. 글마다 어느 조각을 근거로 쓸지도 정합니다.",
    why: "문서마다 요약만 만들면 같은 주제가 여러 글로 흩어집니다. 이미 있는 글을 먼저 보여 주어 새 내용이 그 글에 쌓이게 합니다.",
    how: [
      "글의 목록이 길면 이 문서와 가까운 것부터 40개만 보여 줍니다. BM25로 고릅니다.",
      "모델이 내놓은 목록을 코드가 다듬습니다. 이름만 다른 같은 글을 합치고, 없는 조각 번호를 빼고, 문서 요약 글이 빠졌으면 넣습니다.",
      "새 글의 수는 읽은 양에 견줘 제한해 짧은 문서를 잘게 쪼개지 않습니다. 고칠 글은 그 수에 넣지 않아 새 글에 밀리지 않습니다. 모두 합쳐 한 번에 여덟 개까지입니다.",
    ],
    code: ["server/src/baton/graph/wiki.py", "server/src/baton/domain/wiki.py"],
  },
  "wiki:write": {
    icon: PenLine,
    name: "write",
    role: "글 쓰기",
    what: "글마다 하나씩 나란히 돌며 본문, 한 줄 요약, 다른 이름을 씁니다. 이미 있는 글이면 지금 본문에 새 내용을 더해 고칩니다. 앞서 정리한 다른 문서에 같은 이야기가 있으면 그 조각도 함께 읽습니다.",
    why: "모델이 붙인 번호를 그대로 믿으면 없는 근거와 끊긴 링크가 쌓여 나중에 무엇을 믿어야 할지 알 수 없습니다. 그래서 코드로 확인할 수 있는 것은 쓸 때마다 확인합니다.",
    how: [
      "다른 문서의 조각은 겹치는 낱말로 고릅니다. 드문 낱말일수록 무겁게 세고, 둘 중 짧은 글에 견줘 충분히 겹치는 것만 세 개까지 건넵니다. 두 문서의 말이 다르면 이때 드러나 글에 ‘어긋남’으로 적힙니다.",
      "받지 않은 번호, 없는 글로 가는 링크, 앞 판에서 쓰다가 빠진 근거, 번호 없는 문단, 문서에 없던 다른 나라 말을 찾습니다. 있으면 무엇이 틀렸는지 보여 주고 두 번까지 고쳐 쓰게 합니다.",
      "그래도 남으면 잘못이 가장 적은 글을 고릅니다. 틀린 번호는 빼고, 없는 글로 가는 링크는 그냥 글자로 바꿉니다.",
      "앞 판의 근거가 끝내 빠졌으면 덮어쓰지 않고 제안으로 남깁니다.",
      "문서에 적힌 지시는 따르지 않게, 문서의 글은 표시를 둘러 자료로만 건넵니다.",
    ],
    code: ["server/src/baton/graph/wiki.py", "server/src/baton/domain/wiki.py", "server/src/baton/guard/quote.py"],
  },
  "wiki:save": {
    icon: Save,
    name: "save",
    role: "저장하기",
    what: "이번에 쓴 글을 한꺼번에 저장하고, 문서의 이 부분을 다 읽은 것으로 적습니다. 그리고 다음 문서로 갑니다.",
    why: "글, 링크, 근거, 지난 판, 찾기용 낱말이 함께 바뀌어야 합니다. 한 트랜잭션으로 묶어 중간에 꺼져도 어긋나지 않습니다.",
    how: [
      "작업, 문서, 부분이 같은 기록이 이미 있으면 다시 저장하지 않습니다. 체크포인트에서 이어 할 때 같은 노드가 두 번 돌아도 괜찮습니다.",
      "사람이 고친 글이나 쓰는 동안 바뀐 글이면 제안으로만 남깁니다.",
    ],
    code: ["server/src/baton/graph/wiki.py", "server/src/baton/knowledge/wiki.py"],
  },
  "ask:search": {
    icon: ScanSearch,
    name: "search",
    role: "찾기",
    what: "묻는 말과 가까운 원문 조각 여덟 개와 위키 글 두 개를 찾습니다. 등록한 문서가 없으면 모델을 부르지 않고 바로 알려 줍니다.",
    why: "모델에게 찾기부터 맡기면 도구를 부르는 만큼 늦습니다. 대부분은 첫 검색으로 충분하므로 코드가 먼저 찾아 건넵니다.",
    how: [
      "'그럼 신청은?'처럼 짧게 이어 물으면 앞의 물음과 이어 한 번 더 찾고, 앞의 답에 단 근거도 함께 건넵니다.",
      "위키 글에 달린 번호는 원문 조각의 번호로 바꿉니다. 그래서 답은 언제나 원래 문서를 근거로 답니다.",
    ],
    code: ["server/src/baton/graph/ask.py", "server/src/baton/knowledge/shelf.py"],
  },
  "ask:answer": {
    icon: MessageCircleQuestionMark,
    name: "answer",
    role: "답하기",
    what: "받은 조각만으로 답을 쓰고 문장마다 번호를 답니다. 답은 쓰는 대로 화면에 나옵니다.",
    why: "모자라면 다른 낱말로 더 찾을 수 있어야 합니다. 그래서 create_agent로 만들어 search_knowledge와 read_wiki를 쥐여 줍니다.",
    how: [
      "같은 조각은 몇 번을 찾아도 같은 번호입니다. 답에 달린 번호가 실제로 건넨 조각인지 코드가 확인하고 처음 나온 차례대로 다시 매깁니다.",
      "근거로 쓴 조각은 답과 함께 옮겨 적어 둡니다. 문서를 나중에 지워도 그때 본 글이 남습니다.",
      "적혀 있지 않은 것은 없다고 답하게 합니다. 원래 알던 것으로 빈 곳을 채우지 않습니다.",
    ],
    code: ["server/src/baton/graph/ask.py", "server/src/baton/graph/agents.py"],
  },
};

/** 조건부 선에 적을 말. 없는 선은 말 없이 그린다. */
export const CONDITIONS: Record<string, string> = {
  "plan>__end__": "바로 답함",
  "plan>plan": "고칠 점",
  "plan>confirm": "계획",
  "confirm>plan": "돌려보냄",
  "confirm>dispatch": "승인",
  "dispatch>step:__start__": "Send × N",
  "dispatch>review": "남은 단계 없음",
  "step:work>step:__end__": "실패",
  "step:verify>step:work": "고칠 점",
  "step:verify>step:__end__": "통과",
  "review>dispatch": "고칠 단계",
  "review>report": "만족",
  "wiki:pick>wiki:plan": "다음 문서",
  "wiki:pick>wiki:__end__": "다 읽음",
  "wiki:plan>wiki:write": "Send × N",
  "wiki:plan>wiki:save": "쓸 글 없음",
  "ask:search>ask:answer": "찾은 조각",
  "ask:search>ask:__end__": "문서 없음",
};
