# Backnd 공지 업로더

Backnd 콘솔에 로그인해서 프로젝트 공지사항을 자동 등록하는 도구입니다.

## 1) 설치

```powershell
cd C:\Users\PC\beomju\python
C:\Users\PC\AppData\Local\Programs\Python\Python313\python.exe -m pip install -r requirements.txt
```

## 2) 설정 파일 준비

민감정보가 포함된 `backend_announcement_ui.json`은 공유하지 말고, 샘플을 복사해서 사용하세요.

```powershell
Copy-Item backend_announcement_ui.sample.json backend_announcement_ui.json
```

그 다음 `backend_announcement_ui.json`에 본인 계정/프로젝트 정보를 입력하세요.

## 3) 실행

```powershell
C:\Users\PC\AppData\Local\Programs\Python\Python313\python.exe backend_Announcement.py
```

## 4) 팀 공유 권장 방식

1. 이 폴더를 사내 private Git 저장소에 업로드
2. `backend_announcement_ui.sample.json`, `README.md`, `requirements.txt` 포함
3. `backend_announcement_ui.json`은 각자 로컬에서 생성해서 사용

## 5) 주요 설정 항목

- `notice.title`, `notice.content`: 기본(영문) 제목/내용
- `notice.ko_title`, `notice.ko_content`: 한글 전용 제목/내용
- `notice.image_path`: 이미지 파일 경로 또는 파일명
- `dry_run`: `true`면 입력만 하고 최종 등록 버튼은 누르지 않음

## 6) 주의사항

- `backend_announcement_ui.json`에는 이메일/비밀번호가 들어가므로 저장소에 커밋하지 마세요.
- `image_path`에 파일명만 입력하면 현재 작업 폴더 하위에서 자동 검색합니다.
