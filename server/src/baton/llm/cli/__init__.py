"""이 PC에 로그인된 CLI(Claude Code, Codex, Antigravity)를 LangChain 채팅 모델로 쓰는 어댑터.

CLI는 저마다 스스로 도구를 실행하는 에이전트다. 여기서는 글쓰기와 도구 고르기만 시키고, 실행은 LangGraph가 한다.

- `chat`, `pool`, `session`, `transcript`, `bridge`, `process`, `errors`: 어느 CLI든 같은 부분
- `claude`, `codex`, `antigravity`: CLI마다 다른 규약
"""
