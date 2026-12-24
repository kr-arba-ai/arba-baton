# 바톤

문서를 등록하면 근거를 달아 답하고(RAG), 읽은 내용을 주제별 글로 정리해 두는(LLM 위키) 지식 앱입니다. 그 지식을 바탕으로 여러 AI 에이전트에게 일을 나눠 맡길 수도 있습니다. 흐름은 LangGraph, 검색과 에이전트와 모델은 LangChain으로 만들었고([쓴 곳](#langgraph와-langchain을-쓴-곳)), 저장은 PostgreSQL 하나로 합니다.

![출장비를 물은 화면. 숙박비와 일비를 더한 답에 번호가 달려 있고, 아래에 근거가 된 규정이 나온다](docs/images/ask.png)

- **어디에 적힌 말인지 보입니다.** 답의 번호를 누르면 원문이 나오고, 문서의 그 자리로 갈 수 있습니다. 문서에 없는 것은 없다고 답합니다.
- **문서와 다른 말로 물어도 찾습니다.** 한국어 낱말 검색(BM25)과 뜻으로 찾는 검색(bge-m3, pgvector)을 함께 씁니다.
- **흩어진 내용이 한 글에 모입니다.** 모델이 문서를 읽고 주제마다 글을 써서 서로 이어 둡니다. 근거 번호와 링크는 저장하기 전에 코드가 확인합니다.
- **밖으로 보내지 않고도 됩니다.** 검색은 이 PC의 CPU에서 돌고, 답과 위키도 로컬 모델에게 맡길 수 있습니다. 위 화면도 이 PC의 Qwen4가 답한 것입니다.

## 문서에 묻기 (RAG)

글, 마크다운, 코드, PDF 파일과 웹 주소를 등록하거나 직접 적은 뒤 물으면 됩니다. "그럼 신청은?"처럼 이어서 물을 수도 있고, 물은 것과 답은 `지난 물음`에 남습니다.

```mermaid
flowchart LR
    doc["문서"] --> cut["조각 나누기<br/>제목 → 문단 → 문장"]
    cut --> words[("낱말<br/>Kiwi 형태소")]
    cut --> vec[("뜻<br/>bge-m3, pgvector")]
    q((물음)) --> bm["낱말로 찾기<br/>BM25"]
    q --> near["뜻으로 찾기<br/>코사인 거리"]
    words --> bm
    vec --> near
    bm --> rrf["순위 합치기<br/>RRF"]
    near --> rrf
    rrf -- "원문 8조각" --> answer["모델이<br/>근거를 달아 답하기"]
    wiki[("위키 글 2개")] --> answer
    answer -. 모자라면 더 찾기 .-> q
```

- **한국어를 낱말로 나눠 찾습니다.** PostgreSQL에는 한국어 사전이 없어 `신청했습니다`와 `신청하는`이 다른 낱말이 됩니다. Kiwi로 낱말을 뽑고 BM25를 SQL로 직접 계산합니다.
- **임베딩 모델은 서버 안에서 돕니다.** 8비트로 줄인 bge-m3를 ONNX Runtime으로 CPU에서 돌립니다. 따로 켜 둘 프로그램이 없고, 그래픽카드 메모리는 로컬 채팅 모델에 남겨 둡니다.
- **두 순위를 그냥 섞지 않습니다.** 흔한 낱말만 겹친 조각과 뜻이 너무 먼 조각은 합치기 전에 뺍니다. 상관없는 물음에 엉뚱한 근거가 붙는 일이 줄어듭니다.
- **찾기는 코드가 먼저 합니다.** 모델에게 찾기부터 맡기면 도구를 부르는 만큼 늦습니다. 첫 검색으로 모자랄 때만 모델이 다른 낱말로 더 찾습니다.
- **번호는 코드가 맡습니다.** 답에 달린 번호가 실제로 건넨 조각인지 확인합니다. 근거로 쓴 글은 답과 함께 남아, 문서를 나중에 바꾸거나 지워도 그때 본 글을 볼 수 있습니다.

### 재 본 결과

가상 회사의 규정 8개(취업규칙, 휴가, 출장비, 법인카드, 보안 등)를 넣고 정답을 미리 정해 둔 물음 17개를 두 모델에게 물었습니다. 아래는 Claude Sonnet 5.6의 답이고, 로컬 모델의 결과는 [로컬 모델로 돌리기](#로컬-모델로-돌리기-strata--qwen4)에 있습니다. 두 모델 모두 물은 것에는 17개 다 맞게 답했습니다.

| 시험한 것 | 물음 | 답 |
|---|---|---|
| 문서와 다른 말 | 할머니가 돌아가셨는데 며칠 쉴 수 있고 돈도 나와? | 조부모 경조휴가 3일, 경조금 20만 원 |
| 표를 보고 계산 | 과장이 강릉으로 2박 3일 출장 가면 최대 얼마야? | 숙박비 20만 원과 일비 10만 5천 원, 모두 305,000원 |
| 옛 규정이 섞여 있을 때 | 출장 정산은 며칠 안에 해야 해? | 새 규정의 7일. 옛 기준의 14일은 이제 쓰지 않는다고 알림 |
| 여러 문서에 걸친 것 | 입사 2개월 된 신입인데 재택근무 할 수 있어? 연차는? | 취업규칙, 재택근무 지침, 휴가 규정을 함께 보고 답함 |
| 문서에 없는 것 | 회사 주차장 한 달 요금이 얼마야? | 문서에서 찾지 못했다고 답함 |

검색만 따로도 쟀습니다. 문서와 다른 말로 물은 42개 가운데 맞는 조각이 모델에게 건네는 8개 안에 든 물음은 이렇습니다.

| 찾는 방법 | 맞는 조각을 찾은 물음 |
|---|---|
| 낱말만 | 22 / 42 |
| 낱말과 뜻 | **40 / 42** |

Ryzen 7 5700X3D에서 한 번 찾는 데 0.03초쯤 걸립니다. 둘 다 짧은 문서에 만든 사람이 직접 낸 물음으로 잰 작은 시험입니다. 길고 복잡한 문서에서는 이보다 낮을 수 있습니다.

## 문서를 위키로 정리하기 (LLM 위키)

RAG는 물을 때마다 조각을 새로 찾습니다. 위키는 문서를 반영할 때 한 번 읽어 주제별 글로 정리해 두고, 문서를 더하면 이미 있는 글에 새 내용을 보탭니다. 이 방식은 Andrej Karpathy의 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)에서 가져왔습니다.

![위키 글 화면. 새 규정과 옛 기준을 한 글에 모으고, 서로 다른 금액을 노란 칸에 함께 적어 둔 모습](docs/images/wiki.png)

| | 원문에서 찾기 (RAG) | LLM 위키 |
|---|---|---|
| 하는 때 | 물을 때마다 | 문서를 반영할 때 한 번 |
| 잘하는 것 | 숫자, 조건, 이름 하나를 정확히 찾기 | 여러 문서에 흩어진 내용을 한 글로 보기 |
| 드는 것 | 찾는 데는 모델을 부르지 않음 | 문서 하나에 모델을 보통 대여섯 번 부름 |
| 틀리는 모습 | 찾지 못함 | 모델이 잘못 옮김. 그래서 문장마다 근거를 달게 함 |

둘 중 하나를 고르지 않습니다. 물으면 원문과 위키를 함께 찾아 건네고, 위키를 보고 답해도 근거 번호는 원래 문서를 가리킵니다.

```mermaid
flowchart LR
    s((시작)) --> pick["pick<br/>읽을 문서"]
    pick --> plan["plan<br/>고칠 글, 새로 쓸 글"]
    plan == "Send × N" ==> write["write<br/>글 쓰기"]
    write --> check{"코드가 확인<br/>근거 번호, 링크"}
    check -- 틀리면 다시 --> write
    check --> save["save<br/>글, 판, 근거 저장"]
    save -- 다음 문서 --> pick
    pick -- 다 읽음 --> e((끝))
```

- **지어낸 근거가 쌓이지 않습니다.** 받지 않은 번호, 없는 글로 가는 링크, 앞 판에서 빠진 근거를 코드가 찾아 고쳐 쓰게 합니다. 앞 판의 근거가 그래도 빠져 있으면 덮어쓰지 않고 사람에게 묻습니다.
- **문서끼리 말이 다르면 둘 다 적습니다.** 어느 쪽이 맞는지 모델이 정하지 않고 표시해 둡니다.
- **사람이 고친 글은 덮어쓰지 않습니다.** 모델이 쓴 것은 제안으로 남기고, 받아들일지 사람이 정합니다. 판마다 무엇이 바뀌었는지 보고 되돌릴 수 있습니다.
- **좋은 답은 위키에 남깁니다.** 답 아래의 `위키에 남기기`를 누르면 글이 됩니다.
- **마크다운으로 내려받습니다.** 글마다 파일 하나이고, 글끼리의 링크는 Obsidian과 같은 `[[제목]]` 모양입니다.

## 로컬 모델로 돌리기 (Strata + Qwen4)

회사 문서를 밖으로 보내지 않고 쓰는 구성입니다. 채팅 모델은 이 PC(RTX 3080 10GB)에서 Strata로 돌리는 4비트 Qwen4 35B, 임베딩은 바톤 서버 안에서 CPU로 돌리는 bge-m3가 맡습니다. 저장도 이 PC의 PostgreSQL에 합니다.

```mermaid
flowchart LR
    you((물음)) --> baton["바톤<br/>LangGraph, LangChain"]
    subgraph pc["이 PC 안"]
        baton -- 찾기 --> pg[("PostgreSQL<br/>문서, 위키, 벡터")]
        baton -- "임베딩 · CPU" --> bge["bge-m3<br/>ONNX Runtime"]
        baton -- "답과 위키" --> qwen["Qwen4 35B<br/>Strata"]
    end
```

같은 규정 8개와 물음 17개로 견준 결과입니다.

| | Qwen4 35B (Strata) | Claude Sonnet 5.6 |
|---|---|---|
| 물은 것에 맞게 답함 | 17 / 17 | 17 / 17 |
| 답 하나에 걸린 시간 | 3초 ~ 13초 | 3초 ~ 12초 |
| 답에 외국어 낱말이 섞임 | 9개 | 없음 |
| 묻지 않은 덧붙임에서 틀림 | 1개 | 없음 |
| 문서가 가는 곳 | 이 PC 안 | 찾은 조각이 Anthropic으로 감 |

위키도 Qwen4로 만들었습니다. 규정 8개를 읽고 서로 이어진 글 25개로 정리하는 데 14분, 모델 호출 46번이 걸렸습니다. 새 출장비 규정과 옛 기준이 서로 다르게 적은 금액과 정산 기한도 찾아 표시했습니다.

Qwen4는 숫자와 조건은 맞게 찾지만 한국어 문장에 한자나 영어 낱말이 끼어들 때가 있습니다. 위키 글은 코드가 그런 말을 찾아 다시 쓰게 하지만 다 걸러지지는 않고, 묻기의 답에는 이 확인이 없습니다. 그대로 남에게 보낼 글이라면 한 번 읽어 보세요.

- **LangChain 모델로 연결합니다.** Strata는 OpenAI의 Responses API를 흉내 내므로 `ChatOpenAI`를 이어받은 `ChatStrata`로 부릅니다. 도구를 쓰는 동안 앞의 생각을 이어 가고, 생각하는 정도도 Qwen4가 받는 단계(끄기, 낮음, 높음, 아주 높음)에 맞춥니다.
- **다른 회사 모델로 넘어가지 않습니다.** 로컬 모델이 답하지 않으면 다른 로컬 모델로만 넘어가고, 없으면 멈추고 알립니다.
- **요청은 하나씩 처리됩니다.** 위키 글 여러 개를 동시에 시작해도 답은 차례로 옵니다.

쓰려면 Strata 앱에서 모델을 올려 두고, 앱에서 API 키를 만들었으면 `.env`의 `BATON_STRATA_API_KEY`에 적습니다. 그다음 물음 칸 아래에서 Qwen4를 고릅니다.

## 지식으로 일 맡기기

총괄이 요청을 단계로 나누고, 에이전트들이 동시에 일하고, 검토를 거쳐 결과를 돌려줍니다. 에이전트도 묻기와 같은 검색으로 문서와 위키를 찾아 씁니다. MCP로 연결한 Claude Code 같은 다른 AI도 문서를 찾고 위키를 읽을 수 있습니다.

![요청을 적자 계획이 그래프로 그려지고, 승인한 뒤 두 단계가 동시에 일해 투표 페이지를 완성하는 모습](docs/images/run.gif)

위 화면은 API 키 없이 체험하는 데모 모델로 녹화했습니다. 실제 모델은 단계마다 수십 초에서 몇 분이 걸립니다.

- **나눠서 동시에**: 서로 기다릴 필요가 없는 단계는 동시에 진행하고, 간단한 질문에는 바로 답합니다.
- **확인하고 고치기**: 단계마다 결과를 확인해 틀린 곳을 알려 주고 다시 시킵니다. 마지막에 전체를 검토해 부족하면 단계를 더합니다.
- **사람의 승인**: 계획, 명령 실행, 예산 초과는 사람이 정합니다. 한 단계가 승인을 기다리는 동안 나머지 단계는 계속 일합니다.
- **꺼져도 이어서**: 상태를 PostgreSQL에 저장하며 움직입니다. 서버를 다시 켜면 멈춘 곳부터 이어지고, 지난 시점을 골라 다르게 다시 해 볼 수 있습니다. 위키 정리도 같습니다.
- **모델 고르기**: Claude, GPT, Gemini와 Strata나 Ollama로 돌리는 로컬 모델을 에이전트마다 다르게 쓸 수 있습니다. API 키가 없어도 이 PC에 로그인된 Claude Code, Codex(ChatGPT), Antigravity 구독으로 됩니다. 얼마나 깊이 생각할지도 고릅니다.
- **추적과 평가**: 모델 호출마다 토큰, 비용, 시간을 남깁니다. 같은 문제 묶음을 모델이나 설정을 바꿔 가며 돌려 통과율을 비교합니다.

아래는 Claude Opus 5.6에게 시킨 화면입니다. 에이전트가 이 PC에서 명령을 실행하려고 하면 내용을 보여 주고 묻습니다. 개발 에이전트가 답을 기다리는 동안 문서 에이전트는 계속 일하고 있습니다.

![진행 화면. 한 단계는 노란색으로 명령의 승인을 기다리고, 나란히 있는 다른 단계는 파란색으로 일하는 중](docs/images/approval.png)

<details>
<summary>화면 더 보기: 계획, 결과, 추적, 구조, 휴대폰</summary>

**계획.** 단계마다 누가 무엇을 할지 먼저 보여 줍니다. 그대로 시작하거나, 직접 고치거나, 바꾸고 싶은 점을 적어 다시 세우게 합니다.

![계획 화면. 왼쪽에 단계 세 개와 시작하기 단추, 오른쪽에 단계의 순서를 그린 그래프와 첫 단계의 자세한 지시](docs/images/plan.png)

**결과.** HTML, 마크다운, 표, 이미지, 코드를 앱 안에서 바로 열고, 이어서 요청할 수도 있습니다.

![끝난 작업 화면. 왼쪽에 요약과 표, 오른쪽에 에이전트가 만든 HTML 페이지의 미리 보기](docs/images/result.png)

**추적.** 누가 언제 모델을 불러 토큰과 돈을 얼마나 썼는지 봅니다. 줄을 누르면 주고받은 내용이 나옵니다.

![추적 화면. 모델 호출 64번이 시간 순서대로 막대로 그려진 모습](docs/images/trace.png)

**구조와 휴대폰.** 앱 안에서 지금 돌고 있는 LangGraph 그래프를 그대로 보고, 노드를 눌러 하는 일과 이렇게 만든 이유를 읽습니다.

<p>
  <img src="docs/images/graph.png" width="74%" alt="구조 화면. LangGraph 그래프의 노드와 화살표, 고른 노드의 설명">
  <img src="docs/images/phone.png" width="21%" alt="휴대폰 크기의 진행 화면. 위에 그래프, 아래에 고른 단계의 결과">
</p>

</details>

### 실제로 시켜 본 일

| 시킨 일 | 시간 | 모델 호출 | 토큰 (읽음 / 씀) | 비용 |
|---|---|---|---|---|
| 다운로드 수 CSV를 분석해 그래프가 든 페이지와 요약 글 만들기 | 10분&nbsp;8초 | 64번 | 212만&nbsp;/&nbsp;8.7만 | $3.51 |
| 등록한 문서를 찾아 질문과 답 6개를 글과 CSV로 정리하기 | 1분&nbsp;25초 | 18번 | 24만&nbsp;/&nbsp;1.1만 | $0.51 |

Claude Opus 5.6을 구독으로 썼고, 비용은 같은 양을 API로 썼을 때의 값입니다. 읽은 토큰의 70~80%는 프롬프트 캐시에서 왔습니다. 시간에서 사람의 답을 기다린 동안은 뺐습니다. 첫 번째 일에서는 도중에 서버를 껐다 켰고, 전체 검토가 요약 글에서 틀린 문장을 찾아 고치는 단계를 하나 더했습니다.

## LangGraph와 LangChain을 쓴 곳

**LangGraph**는 일의 순서를 맡습니다. 어디로 갈 수 있는지, 몇 번까지 되풀이하는지, 어디서 멈추는지를 그래프가 정합니다. **LangChain**은 그 안의 한 칸을 맡습니다. 문서를 찾고, 모델을 부르고, 도구를 쓰는 부분입니다.

### LangGraph: 그래프 세 개

| 그래프 | 노드 | 코드 |
|---|---|---|
| 묻기 (RAG) | `search` → `answer` | [`graph/ask.py`](server/src/baton/graph/ask.py) |
| 위키 정리 | `pick` → `plan` → `write` × N → `save` → 다음 문서 | [`graph/wiki.py`](server/src/baton/graph/wiki.py) |
| 일 맡기기 | 아래 그림. 단계 하나하나는 하위 그래프 `step` | [`graph/build.py`](server/src/baton/graph/build.py), [`graph/step.py`](server/src/baton/graph/step.py) |

```mermaid
flowchart LR
    s((시작)) --> prepare["prepare<br/>배경 모으기"]
    prepare --> plan["plan<br/>총괄이 계획"]
    plan -- 바로 답함 --> e1((끝))
    plan --> confirm["confirm<br/>사람의 확인"]
    confirm -- 돌려보냄 --> plan
    confirm --> dispatch["dispatch<br/>나눠 주기"]
    dispatch == "Send × N" ==> work
    subgraph step["step · 단계마다 하나씩"]
        work["work<br/>맡은 일"] --> verify["verify<br/>결과 확인"]
        verify -- 고칠 점 --> work
    end
    verify --> dispatch
    dispatch -- 남은 단계 없음 --> review["review<br/>전체 검토"]
    review -- 고칠 단계 --> dispatch
    review --> report["report<br/>보고"]
    report --> e2((끝))
```

모델은 계획, 일, 검토만 하고 다음에 어디로 갈지는 코드가 정합니다. 그래서 진짜 모델 없이도 흐름을 시험할 수 있습니다.

| LangGraph 기능 | 바톤에서 하는 일 | 코드 |
|---|---|---|
| `StateGraph`, 하위 그래프 | 위의 세 그래프. 셋 다 같은 실행 관리자가 돌려 멈추기, 이어 하기, 기록이 똑같이 됨 | [`graph/state.py`](server/src/baton/graph/state.py) |
| `Send` | 위키 글 여러 개를 동시에 쓰고, 서로 기다릴 필요 없는 단계를 동시에 시작 | [`graph/wiki.py`](server/src/baton/graph/wiki.py), [`graph/build.py`](server/src/baton/graph/build.py) |
| `interrupt`, `Command(resume=…)` | 계획과 명령의 승인을 기다렸다가 답을 받으면 이어 감 | [`runtime/approvals.py`](server/src/baton/runtime/approvals.py) |
| `AsyncPostgresSaver` | 노드가 끝날 때마다 상태를 저장. 서버가 꺼져도 이어 하고, 지난 시점에서 갈라 냄. 이어 묻는 말의 앞 대화도 여기서 나옴 | [`runtime/manager.py`](server/src/baton/runtime/manager.py) |
| `AsyncPostgresStore` | 에이전트가 기억해 둔 것을 작업이 끝나도 보관 | [`graph/brief.py`](server/src/baton/graph/brief.py) |
| `astream`, `get_stream_writer` | 답의 글자와 진행 상황을 화면으로 바로 보냄 | [`runtime/manager.py`](server/src/baton/runtime/manager.py), [`context.py`](server/src/baton/context.py) |
| `RetryPolicy` | 답의 형식이 틀리면 그 노드만 다시 함 | [`graph/build.py`](server/src/baton/graph/build.py) |

### LangChain: 검색, 에이전트, 모델

| LangChain 기능 | 바톤에서 하는 일 | 코드 |
|---|---|---|
| `BaseRetriever` | 낱말과 뜻을 합친 검색을 표준 검색기로 만듦. 묻기 그래프가 이것으로 찾음 | [`knowledge/service.py`](server/src/baton/knowledge/service.py) |
| `Embeddings` | ONNX Runtime으로 돌리는 bge-m3를 표준 임베딩으로 만듦. 설정만 바꾸면 OpenAI나 Ollama의 임베딩으로 바뀜 | [`llm/bge.py`](server/src/baton/llm/bge.py) |
| `create_agent` | 답하고 위키를 쓰는 사서와 일하는 팀 6개, 모두 7개의 에이전트 | [`graph/agents.py`](server/src/baton/graph/agents.py) |
| `@tool` | 문서 찾기(`search_knowledge`), 위키 읽기(`read_wiki`), 파일, 명령, 웹 | [`tools/knowledge.py`](server/src/baton/tools/knowledge.py) |
| 미들웨어 | 모든 에이전트에 최대 12개를 겹침. LangChain에 있는 재시도, 대체 모델, 호출 횟수 제한, 대화 요약에 승인, 예산, 개인정보 가리기, 기록을 직접 만들어 더함 | [`graph/middleware/`](server/src/baton/graph/middleware/__init__.py) |
| `ProviderStrategy` | 계획, 검토, 위키의 글 목록을 정해진 형식으로 받음 | [`graph/agents.py`](server/src/baton/graph/agents.py) |
| `BaseChatModel` | Claude Code, Codex, Antigravity 구독 CLI를 LangChain 모델로 만듦. API 모델과 바꿔 끼울 수 있음 | [`llm/cli/chat.py`](server/src/baton/llm/cli/chat.py) |
| `ChatOpenAI` 이어받기 | Strata로 돌리는 로컬 Qwen4를 부름 | [`llm/strata.py`](server/src/baton/llm/strata.py) |
| `init_chat_model` | OpenAI, Gemini, Ollama 등 여러 회사의 모델을 한 방법으로 부름 | [`llm/registry.py`](server/src/baton/llm/registry.py) |
| `AsyncCallbackHandler` | 모델 호출마다 토큰, 비용, 시간을 기록 | [`runtime/tracer.py`](server/src/baton/runtime/tracer.py) |
| `MCPAdapter` | 외부 MCP 서버의 도구를 LangChain 도구로 가져옴 | [`tools/mcp.py`](server/src/baton/tools/mcp.py) |

나머지는 FastAPI와 SSE(서버), PostgreSQL과 pgvector(저장), Kiwi(한국어 형태소), React 19와 React Flow(화면)입니다. Python 3.13 이상과 TypeScript로 썼습니다.

만들면서 풀어야 했던 문제는 이렇습니다.

- **승인 하나가 모두를 세우지 않게**: `interrupt()`는 나란히 도는 노드가 모두 끝나야 답을 받습니다. 그래서 다른 단계가 일하는 동안에는 자리에서 기다리고, 모두 멈췄을 때만 그래프를 내려놓습니다.
- **구독 CLI를 LangChain 모델로**: Claude Code, Codex, Antigravity는 도구를 스스로 실행합니다. 도구 호출을 중간에서 붙잡아 LangGraph가 실행하게 해서, 승인과 개인정보 처리와 기록이 API 모델과 똑같이 걸립니다.
- **복구가 따로 없는 복구**: 처음 시작할 때, 승인 뒤에 깨어날 때, 서버가 죽었다 살아날 때가 같은 코드를 지납니다. 무엇을 할 차례인지는 언제나 DB를 보고 정합니다.

자세한 설명과 그림, 고르지 않은 방법과 그 이유는 [docs/architecture.md](docs/architecture.md)에 있습니다.

## 설치

Windows에서 만들고 시험했습니다. 켜고 끄는 스크립트는 PowerShell용입니다.

필요한 것은 [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js](https://nodejs.org) 22.22 이상, PostgreSQL 14 이상(17에서 시험)입니다. Python은 uv가 알아서 준비합니다.

1. 저장소를 받아 그 폴더로 들어갑니다.

2. 설정 파일을 만들고 `BATON_DATABASE_URL`을 채웁니다. 이미 쓰는 DB여도 됩니다. 표는 `baton` 스키마 안에만 만듭니다.

   ```powershell
   Copy-Item .env.example .env
   ```

3. 켭니다. 처음에는 패키지를 설치하고 화면을 빌드하느라 몇 분 걸립니다.

   ```powershell
   .\start.ps1
   ```

4. 브라우저에 http://127.0.0.1:18470 이 열리면 일을 맡깁니다. 키가 없으면 입력칸의 모델 단추에서 **데모 모델**을 골라 흐름부터 볼 수 있습니다.

끌 때는 `.\stop.ps1`을 씁니다. 하던 작업은 다음에 켜면 이어집니다. 무엇이 빠졌는지 보려면 `server` 폴더에서 `uv run baton doctor`를 실행합니다.

### 지식 켜기

등록한 문서에서 낱말로 찾고 묻는 것은 설치한 그대로 됩니다. 뜻으로도 찾으려면 두 가지를 더합니다.

1. DB에 pgvector를 설치하고 `CREATE EXTENSION vector;`를 실행합니다.
2. `.env`에 `BATON_EMBEDDING_MODEL=local:bge-m3`를 적고 다시 켭니다. 처음 한 번 모델 파일 585MB를 받고, 서버가 메모리를 1.9GB쯤 씁니다.

임베딩은 등록한 뒤 뒤에서 채우므로 기다리지 않아도 되고, 먼저 등록해 둔 문서도 채웁니다. 위키는 `지식` 화면에서 `위키에 반영`을 눌러 만듭니다. 묻기와 위키에 쓸 모델은 물음 칸 아래에서 고릅니다.

### 메뉴

| 메뉴 | 하는 일 |
|---|---|
| 지식 | 문서에 묻기, 위키 읽고 고치기, 파일·웹 주소·직접 쓴 글 등록하기, 에이전트가 남긴 기억 관리 |
| 새 작업 | 요청을 적고 파일을 붙여 맡기기, 모델과 승인 방식 고르기 |
| 작업 | 지난 작업 찾기, 이어서 요청하기, 실패한 단계 다시 하기 |
| 승인함 | 모든 작업의 답을 기다리는 일을 한곳에서 처리하기 |
| 에이전트 | 맡은 일, 쓸 도구, 모델 바꾸기, 팀원 더하기, MCP 서버 연결 |
| 평가 | 문제 묶음을 만들어 돌리고 앞선 결과와 비교 |
| 사용량 | 날짜, 모델, 에이전트별 토큰과 환산 비용 |
| 구조 | 전체 구조와 그래프를 눌러 가며 읽기 |
| 설정 | 모델 연결 상태, 기본 모델·가벼운 모델·대신 쓸 모델과 저마다 생각하는 정도, 승인 방식, 예산, 개인정보 가리기, 요금 |

### 모델

| 이름 | 필요한 것 |
|---|---|
| `claude-code:claude-opus-5-6` | 이 PC에 설치하고 로그인한 Claude Code. 처음 설정은 이것입니다. |
| `codex:gpt-6-luna` | 이 PC에 설치하고 로그인한 Codex CLI (ChatGPT 구독) |
| `antigravity:gemini-helium` | 이 PC에 설치하고 로그인한 Antigravity CLI |
| `anthropic:claude-opus-5-6` | `ANTHROPIC_API_KEY` |
| `openai:gpt-6-luna` | `OPENAI_API_KEY` |
| `google_genai:gemini-3.8-flash` | `GOOGLE_API_KEY` |
| `strata:qwen4-35b-a3b-ud-q4_k_xl` | 켜 둔 Strata 앱과 올려 둔 모델. 앱에서 API 키를 만들었으면 `BATON_STRATA_API_KEY` |
| `ollama:qwen3` | 켜 둔 Ollama와 받아 둔 모델 |
| `compatible:모델이름` | OpenAI 형식을 따르는 서버의 `BATON_COMPATIBLE_BASE_URL` |
| `demo:team` | 없음. 정해진 답을 내는 가짜 모델 |

키는 `.env`에 적고 서버를 다시 켭니다. 기본 모델은 `.env`나 설정 화면에서 바꾸고, 작업이나 에이전트마다 다르게 고를 수도 있습니다.

**생각하는 정도**는 모델마다 고를 수 있는 단계와 기본값이 다릅니다. 화면에는 고른 모델이 받는 단계만 나옵니다. 설정에서 기본 모델, 가벼운 모델(결과 확인과 요약), 대신 쓸 모델의 단계를 저마다 고르고, 작업이나 에이전트마다 다르게 정할 수도 있습니다. 나머지 모델이 평소에 쓸 단계는 `모델 연결`에서 제공자를 펼쳐 정합니다. 에이전트에 정한 단계를 모델이 받지 않으면 가장 가까운 단계로 바꿔 부릅니다.

**로컬 모델**로 하는 작업은 그 모델이 답하지 않아도 다른 회사 모델로 넘어가지 않고, 다른 로컬 모델로만 넘어갑니다. 작업의 내용을 이 PC 밖으로 보내지 않으려는 것입니다. 다만 에이전트에 다른 회사 모델을 따로 정해 두었거나, 에이전트가 웹 페이지를 읽거나 외부 도구를 쓰면 그쪽으로는 내용이 갈 수 있습니다.

> [!IMPORTANT]
> 구독(Claude Code, Codex, Antigravity)은 자기 PC에서 혼자 쓸 때만 고르세요. 다른 사람에게 서비스로 제공하려면 API 키를 써야 합니다. 바톤은 Anthropic, OpenAI, Google과 관계없는 개인 프로젝트입니다.

### 더 붙일 수 있는 것

- **다른 AI에서 바톤 쓰기**: MCP 주소는 `http://127.0.0.1:18470/mcp`입니다. 일을 맡기는 것 말고도, 등록한 문서를 찾고 위키 글을 읽게 할 수 있습니다. Claude Code라면 아래처럼 등록합니다. 위험한 일의 승인은 그대로 바톤 화면에서 합니다.

  ```powershell
  claude mcp add --transport http baton http://127.0.0.1:18470/mcp
  ```

- **LangSmith**: `.env`에서 `LANGSMITH_TRACING=true`로 바꾸면 같은 기록을 LangSmith에서도 봅니다. 개인정보는 가려서 보냅니다.

## 안전장치

- **명령은 묻고 실행합니다.** 작업 폴더 안을 읽기만 하는 명령은 묻지 않습니다. 한꺼번에 지우기, 시스템 설정, 외부 공개처럼 되돌리기 어려운 명령은 `알아서 하기`를 골라도 묻습니다.
- **파일은 작업 폴더 안에서만** 읽고 씁니다. `.env`와 개인 키 파일은 열지 않습니다.
- **개인정보**: 전화번호, 이메일, 주민등록번호, 카드 번호와 비밀값은 표식으로 바꿔 모델에 보냅니다. 정해진 모양으로 찾기 때문에 놓치는 값이 있을 수 있습니다.
- **예산**: 작업마다 한도를 정하면 닿았을 때 멈추고 묻습니다. 비용은 호출이 끝나야 알 수 있어 마지막 한 번은 조금 넘을 수 있습니다.
- **접속**: 기본은 이 PC에서만 열립니다. 다른 기기에 열려면 접속 키를 정해야 하고, 없으면 서버가 켜지지 않습니다. 인터넷에 열 때는 HTTPS를 처리하는 프록시 뒤에 두세요.

> [!WARNING]
> 명령을 컨테이너로 격리하지 않습니다. 허락한 명령은 이 PC의 권한으로 실행되니 내용을 읽고 허락하세요.

## 알아 둘 점

- 나란히 시작한 단계가 모두 끝나야 다음 단계들이 시작됩니다.
- 서버는 하나만 켜야 합니다. 여러 대로 늘리는 기능은 없습니다.
- 혼자 쓰는 앱입니다. 접속 키는 하나이고 사용자별 계정과 권한은 없습니다.
- 지난 시점에서 갈라 낸 작업은 그때의 상태로 시작하지만, 파일은 지금 모습이 복사됩니다.
- 위키는 모델이 쓴 글입니다. 근거 번호가 진짜 문서를 가리키는지는 코드가 확인하지만, 문장이 그 근거와 맞는지는 번호를 눌러 봐야 합니다. 문서끼리 다른 말도 모델이 읽고 찾으므로 빠뜨리는 것이 있을 수 있습니다.
- 문서 하나를 위키로 정리하는 데 모델을 보통 대여섯 번 부릅니다. 누르기 전에 몇 번쯤 부를지 보여 주고, 설정에서 켜기 전에는 저절로 정리하지 않습니다.
- Claude Code, Codex, Antigravity CLI의 입출력 형식이 바뀌면 그 모델을 고쳐야 할 수 있습니다.
- Antigravity는 도구를 한 번에 하나씩 부르고 그림을 받지 못합니다. 고른 모델의 서버에 빈자리가 없으면 CLI가 1분쯤 쉬었다가 다시 부르기 때문에 답이 몇 분 늦을 수 있습니다. 그동안 화면에 다시 시도하는 중이라고 나옵니다. 바톤이 쓴 대화는 끝나면 지우지만, CLI가 남기는 작은 기록 폴더는 `~/.gemini/antigravity-cli/brain`에 그대로 쌓입니다.
- Strata는 요청을 하나씩 처리합니다. 단계를 동시에 시작해도 로컬 모델의 답은 차례로 옵니다.

## 개발과 시험

화면을 고치면서 볼 때는 서버를 켠 채 `web` 폴더에서 `npm run dev`를 실행하고 http://127.0.0.1:18471 로 들어갑니다. API 문서는 서버의 `/api/docs`에 있습니다.

서버 시험에는 PostgreSQL이 필요합니다. 시험마다 임시 스키마를 만들고 끝나면 지웁니다. DB에 연결할 수 없으면 그 시험은 건너뜁니다.

```powershell
cd server
$env:BATON_TEST_DATABASE_URL = "postgresql://사용자:비밀번호@127.0.0.1:5432/시험용DB"
uv run pytest
uv run ruff check .
uv run mypy src
```

화면 시험은 두 가지입니다. `e2e`는 빌드한 화면과 데모 모델로 켠 진짜 서버를 브라우저로 눌러 봅니다. 위와 같은 `BATON_TEST_DATABASE_URL`이 필요하고, Windows에서는 설치된 Edge를 씁니다.

```powershell
cd web
npm test
npm run build
npm run e2e
```
