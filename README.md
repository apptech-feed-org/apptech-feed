# apptech-feed

앱테크 자동 참여 내역(공개). 매일 자동으로 참여를 끝낸 이벤트만 `feed/YYYY-MM-DD.json` 에 올립니다.
받는 쪽은 이 목록의 이벤트만 자기 계정으로 참여하면 됩니다.

- `feed/YYYY-MM-DD.json` : `{"date", "complete", "events": [...]}` — `complete` 가 true 면 그날 자동 참여가 끝난 것
- 각 이벤트: `url`, `title`, `org`, `how`(참여 방법), `links`, `prize`, `winners`, `deadline`, `announce`, `answer`(퀴즈·설문 정답, 없으면 빈 문자열)
- 이름·연락처·계정·댓글 문구는 올리지 않습니다.
