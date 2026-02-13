import json
import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import chromedriver_autoinstaller
import tkinter as tk
from tkinter import messagebox, ttk
from selenium import webdriver
from selenium.common.exceptions import ElementClickInterceptedException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.action_chains import ActionChains


Locator = Tuple[str, str]
DEFAULT_TIMEOUT = 8
SETTINGS_PATH = Path(__file__).with_name("backend_announcement_ui.json")


def canonicalize_text(value: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\uac00-\ud7a3]+", "", value).lower()


def resolve_image_upload_path(raw_value: str) -> Path:
    value = str(raw_value).strip()
    if not value:
        raise RuntimeError("이미지 경로 또는 파일명이 비어 있습니다.")

    raw_path = Path(value).expanduser()
    if raw_path.is_absolute() and raw_path.exists():
        return raw_path.resolve()

    cwd_candidate = (Path.cwd() / value).resolve()
    if cwd_candidate.exists():
        return cwd_candidate

    script_candidate = (Path(__file__).resolve().parent / value).resolve()
    if script_candidate.exists():
        return script_candidate

    # 파일명만 입력된 경우 현재 폴더 기준으로 하위 폴더까지 검색
    if raw_path.name == value:
        for found in Path.cwd().rglob(value):
            if found.is_file():
                return found.resolve()

    raise RuntimeError(
        f"이미지 파일을 찾지 못했습니다. 입력값='{value}' "
        f"(기준 경로: {Path.cwd()})"
    )


def build_driver(headless: bool = False) -> webdriver.Chrome:
    # 가능하면 크롬드라이버를 자동 설치하고, 실패해도 Selenium Manager 경로를 사용
    try:
        chromedriver_autoinstaller.install()
    except Exception:
        pass

    options = webdriver.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    if headless:
        options.add_argument("--headless=new")
    return webdriver.Chrome(options=options)


def wait_overlays_gone(driver, timeout=8):
    # 모달/팝오버 배경이 사라질 때까지 대기
    overlays = [
        (By.CSS_SELECTOR, ".MuiBackdrop-root"),
        (By.CSS_SELECTOR, "div[role='presentation']"),  # 팝오버 컨테이너
    ]
    end = time.time() + timeout
    while time.time() < end:
        still = False
        for by, sel in overlays:
            els = driver.find_elements(by, sel)
            # display:none 또는 크기가 0이면 무시
            for e in els:
                try:
                    if e.is_displayed() and e.size.get("height", 0) > 0 and e.size.get("width", 0) > 0:
                        still = True
                        break
                except Exception:
                    continue
            if still:
                break
        if not still:
            return
        time.sleep(0.15)

def smart_click(driver, element):
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    wait_overlays_gone(driver, timeout=4)
    time.sleep(0.05)
    try:
        element.click()
    except ElementClickInterceptedException:
        wait_overlays_gone(driver, timeout=6)
        try:
            # 일반 click 실패 시 ActionChains로 재시도
            ActionChains(driver).move_to_element(element).pause(0.05).click().perform()
        except Exception:
            driver.execute_script("arguments[0].click();", element)


def click_any(driver: webdriver.Chrome, locators: Sequence[Locator], timeout: int = DEFAULT_TIMEOUT) -> bool:
    for by, value in locators:
        try:
            element = WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, value)))
            smart_click(driver, element)
            return True
        except TimeoutException:
            continue
        except Exception:
            continue
    return False


def fill_any(
    driver: webdriver.Chrome,
    locators: Sequence[Locator],
    value: str,
    timeout: int = DEFAULT_TIMEOUT,
) -> bool:
    for by, locator_value in locators:
        try:
            element = WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, locator_value)))
            element.clear()
            element.send_keys(value)
            return True
        except TimeoutException:
            continue
        except Exception:
            continue
    return False


def has_any(driver: webdriver.Chrome, locators: Sequence[Locator], timeout: int = 2) -> bool:
    for by, value in locators:
        try:
            WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, value)))
            return True
        except TimeoutException:
            continue
    return False


def dismiss_update_popup(driver: webdriver.Chrome, timeout: float = 0.0, max_repeat: int = 2) -> bool:
    # 화면 전환 시 뜨는 업데이트 안내 팝업의 "확인" 버튼을 닫음
    popup_xpath = (
        "//button[@type='button' and contains(@class,'MuiButton-root') "
        "and contains(@class,'MuiButton-containedPrimary') "
        "and contains(@class,'MuiButton-sizeLarge') "
        "and normalize-space()='확인']"
        " | "
        "//div[@role='dialog']//button[contains(@class,'MuiButton-root') "
        "and contains(@class,'MuiButton-containedPrimary') "
        "and normalize-space()='확인']"
    )
    dismissed = False
    for _ in range(max_repeat):
        clicked = False
        for button in driver.find_elements(By.XPATH, popup_xpath):
            try:
                if not (button.is_displayed() and button.is_enabled()):
                    continue
                # 팝업의 확인 버튼은 바로 클릭 우선, 실패하면 일반 클릭 재시도
                try:
                    driver.execute_script("arguments[0].click();", button)
                except Exception:
                    button.click()
                time.sleep(0.05)
                dismissed = True
                clicked = True
                break
            except Exception:
                continue
        if not clicked:
            break
    return dismissed


def login_console(driver: webdriver.Chrome, base_console_url: str, email: str, password: str) -> None:
    driver.get(base_console_url.rstrip("/"))
    dismiss_update_popup(driver)

    if has_any(driver, [(By.ID, "username"), (By.XPATH, "//input[@type='email']")], timeout=2):
        if not fill_any(driver, [(By.ID, "username"), (By.XPATH, "//input[@type='email']")], email):
            raise RuntimeError("Could not find login id input.")
        if not fill_any(driver, [(By.ID, "password"), (By.XPATH, "//input[@type='password']")], password):
            raise RuntimeError("Could not find login password input.")
        if not click_any(
            driver,
            [
                (By.XPATH, "//button[@type='submit']"),
                (By.XPATH, "//button[contains(., '로그인')]"),
                (By.XPATH, "//button[contains(., 'Log in')]"),
            ],
        ):
            raise RuntimeError("로그인 버튼을 클릭하지 못했습니다.")
        click_any(
            driver,
            [
                (By.XPATH, "//button[contains(., '확인')]"),
                (By.XPATH, "//button[contains(., 'OK')]"),
            ],
            timeout=2,
        )
        dismiss_update_popup(driver, timeout=2)

    open_notice_home(driver, base_console_url)


def open_notice_home(driver: webdriver.Chrome, base_console_url: str) -> None:
    previous_handles = list(driver.window_handles)

    # 대시보드의 공지사항 버튼은 새 탭(target="_blank")으로 열릴 수 있음
    clicked = click_any(
        driver,
        [
            (By.XPATH, "//a[@href='/ko/notice' and contains(., '공지사항')]"),
            (By.XPATH, "//a[contains(@href, '/notice') and contains(., '공지사항')]"),
            (By.CSS_SELECTOR, "a[href='/ko/notice']"),
            (By.CSS_SELECTOR, "a[href$='/notice']"),
        ],
        timeout=3,
    )

    if clicked:
        try:
            WebDriverWait(driver, 1.5).until(lambda d: len(d.window_handles) > len(previous_handles))
            new_handles = [h for h in driver.window_handles if h not in previous_handles]
            if new_handles:
                driver.switch_to.window(new_handles[-1])
                dismiss_update_popup(driver, timeout=2)
        except TimeoutException:
            # 같은 탭으로 이동한 경우도 정상
            pass
    else:
        driver.get(base_console_url.rstrip("/") + "/notice")
        dismiss_update_popup(driver, timeout=2)

    WebDriverWait(driver, DEFAULT_TIMEOUT).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    dismiss_update_popup(driver, timeout=2)
    if "notice" not in driver.current_url:
        driver.get(base_console_url.rstrip("/") + "/notice")
        WebDriverWait(driver, DEFAULT_TIMEOUT).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        dismiss_update_popup(driver, timeout=2)


def open_project_list(driver: webdriver.Chrome, base_console_url: str) -> None:
    driver.get(base_console_url.rstrip("/") + "/project")
    WebDriverWait(driver, DEFAULT_TIMEOUT).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    dismiss_update_popup(driver, timeout=2)


def collect_project_candidates(driver: webdriver.Chrome) -> List[str]:
    nodes = driver.find_elements(
        By.XPATH,
        "//a|//button|//div[@role='button']|//div[contains(@class,'MuiButtonBase-root')]",
    )
    names: List[str] = []
    for node in nodes:
        text = (node.text or "").strip().replace("\n", " ")
        if text and text not in names:
            names.append(text)
        if len(names) >= 25:
            break
    return names


def open_project_switcher(driver):
    # 상단 프로젝트 전환 버튼 클릭
    candidates = [
        (By.XPATH, "//header//*[contains(., 'Mr') or contains(., 'Test')][@role='button']"),
        (By.XPATH, "//header//button[contains(@class,'MuiButtonBase-root')]"),
        (By.XPATH, "//div[contains(@class,'MuiToolbar-root')]//div[contains(@class,'MuiButtonBase-root')]"),
        (By.XPATH, "//*[contains(@class,'MuiAppBar-root')]//*[contains(@class,'MuiButtonBase-root')]"),
        # 마지막 폴백: 상단 첫 번째 버튼 영역
        (By.XPATH, "(//header//*[self::button or @role='button' or contains(@class,'MuiButtonBase-root')])[1]"),
    ]
    for by, val in candidates:
        try:
            el = WebDriverWait(driver, 4).until(EC.element_to_be_clickable((by, val)))
            smart_click(driver, el)
            # 메뉴가 열렸는지 확인
            WebDriverWait(driver, 4).until(
                EC.presence_of_element_located((By.XPATH, "//ul[@role='menu'] | //div[@role='menu'] | //div[contains(@class,'MuiPopover-root')]"))
            )
            return
        except TimeoutException:
            continue
    raise RuntimeError("프로젝트 전환 버튼을 찾지 못했습니다.")

def select_project_from_menu(driver, project_name: str, match_text: str = ""):
    target = (match_text or project_name).strip()
    if not target:
        raise RuntimeError("Empty project matcher.")

    open_project_switcher(driver)

    # 드롭다운(메뉴/팝오버)에서 텍스트 기준으로 클릭
    xpaths = [
        f"//ul[@role='menu']//li[.//*[normalize-space()='{target}'] or normalize-space()='{target}']",
        f"//div[@role='menu']//*[self::li or self::div or self::button][.//*[normalize-space()='{target}'] or normalize-space()='{target}']",
        f"//*[contains(@class,'MuiPopover-root')]//*[self::li or self::div or self::button][.//*[normalize-space()='{target}'] or normalize-space()='{target}']",
        # 부분 일치
        f"//ul[@role='menu']//li[contains(., '{target}')]",
        f"//*[contains(@class,'MuiPopover-root')]//*[self::li or self::div or self::button][contains(., '{target}')]",
    ]

    last_err = None
    for xp in xpaths:
        try:
            el = WebDriverWait(driver, 4).until(EC.element_to_be_clickable((By.XPATH, xp)))
            smart_click(driver, el)
            wait_overlays_gone(driver, timeout=6)
            time.sleep(0.2)
            dismiss_update_popup(driver, timeout=2)
            return
        except Exception as e:
            last_err = e

    raise RuntimeError(f"프로젝트 메뉴에서 '{target}' 클릭에 실패했습니다: {last_err}")



def select_project_by_name(driver, project_name: str, match_text: str = "") -> None:
    select_project_from_menu(driver, project_name, match_text)


def open_project(driver: webdriver.Chrome, base_console_url: str, project_name: str, match_text: str, project_url: str) -> None:
    if project_url.strip():
        driver.get(project_url.strip())
        WebDriverWait(driver, DEFAULT_TIMEOUT).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        dismiss_update_popup(driver, timeout=2)
        click_any(
            driver,
            [
                (By.XPATH, "//div[contains(@class,'project-build')]"),
                (By.XPATH, "//button[contains(., '개발')]"),
                (By.XPATH, "//button[contains(., 'Development')]"),
            ],
            timeout=1.5,
        )
        time.sleep(0.2)
        return

    open_project_list(driver, base_console_url)
    select_project_by_name(driver, project_name, match_text)


def open_notice_page(driver: webdriver.Chrome) -> None:
    dismiss_update_popup(driver, max_repeat=4)
    wait_overlays_gone(driver, timeout=4)

    # 1) 현재 화면에서 공지 메뉴 클릭 시도
    menu_locators: List[Locator] = [
        (By.XPATH, "//a[contains(@href, 'baseNotice')]"),
        (By.XPATH, "//*[self::a or self::button or @role='button'][contains(., '공지')]"),
        (By.XPATH, "//*[contains(@class,'MuiListItemButton')][contains(., '공지')]"),
    ]
    click_any(driver, menu_locators, timeout=2)
    dismiss_update_popup(driver, max_repeat=4)

    # 2) 프로젝트 URL에서 공지 경로를 직접 구성
    current = driver.current_url
    m = re.search(r"(https://console\.thebackend\.io(?:/ko)?/project/[^/?#]+)", current)
    if not m:
        raise RuntimeError(f"프로젝트 루트를 찾지 못했습니다. current_url={current}")

    urls: List[str] = []
    if "/baseNotice" in current:
        urls.append(current)
    urls.extend([m.group(1) + "/baseNotice", m.group(1) + "/baseNotice/"])
    urls = list(dict.fromkeys(urls))

    for url in urls:
        driver.get(url)
        WebDriverWait(driver, DEFAULT_TIMEOUT).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        dismiss_update_popup(driver, max_repeat=4)
        wait_overlays_gone(driver, timeout=4)
        dismiss_update_popup(driver, max_repeat=4)

        # 공지 탭 진입 후 등록 버튼이 보이면 즉시 클릭
        if has_any(
            driver,
            [
                (By.XPATH, "//button[contains(@class,'ui') and contains(@class,'button')]"),
                (By.XPATH, "//button[.//i[contains(@class,'plus') and contains(@class,'circle')]]"),
                (By.XPATH, "//button[contains(normalize-space(.), '공지사항 등록')]"),
                (By.NAME, "country.0.title"),
            ],
            timeout=2.5,
        ):
            if not has_any(driver, [(By.NAME, "country.0.title")], timeout=1):
                click_notice_register_button(driver, timeout=3)
            WebDriverWait(driver, 4).until(
                EC.presence_of_element_located((By.NAME, "country.0.title"))
            )
            return

    raise RuntimeError("공지 페이지를 열지 못했습니다.")

def click_notice_register_button(driver: webdriver.Chrome, timeout: int = 8) -> None:
    locators: List[Locator] = [
        # 구조 기준: button.ui.button + 텍스트
        (By.XPATH, "//button[contains(@class,'ui') and contains(@class,'button')][contains(., '공지사항 등록')]"),
        # 아이콘 기준: i.plus.circle.icon
        (By.XPATH, "//button[.//i[contains(@class,'plus') and contains(@class,'circle')]]"
                   "[contains(., '공지사항 등록')]"),
        # 텍스트 기준
        (By.XPATH, "//button[contains(normalize-space(.), '공지사항 등록')]"),
        # a 태그로 렌더링된 경우 대비
        (By.XPATH, "//a[contains(normalize-space(.), '공지사항 등록')]"),
    ]
    if not click_any(driver, locators, timeout=timeout):
        raise RuntimeError("공지사항 등록 버튼을 찾지 못했거나 클릭하지 못했습니다.")
    wait_overlays_gone(driver, timeout=6)
    time.sleep(0.1)




def open_notice_form(driver):
    locators = [
        (By.XPATH, "//*[self::button or self::a or self::div][contains(., '공지사항 등록')]"),
        (By.XPATH, "//*[self::button or self::a or self::div][contains(., '등록') and contains(@class,'MuiButton')]"),
        (By.XPATH, "//*[self::button or self::a or self::div][normalize-space()='등록']"),
    ]
    if not click_any(driver, locators, timeout=8):
        raise RuntimeError("공지사항 등록 폼을 열지 못했습니다.")
    wait_overlays_gone(driver, timeout=6)


def ensure_korean_country_fields(driver: webdriver.Chrome) -> None:
    # 이미 한국어용 국가 행이 있으면 그대로 사용
    if has_any(driver, [(By.NAME, "country.1.title"), (By.NAME, "country.1.content")], timeout=0.5):
        return

    plus_locators: List[Locator] = [
        (By.CSS_SELECTOR, "a.item._plus_1ybs3_220"),
        (By.XPATH, "//a[contains(@class,'item') and normalize-space()='+']"),
        (By.XPATH, "//*[self::a or self::button][normalize-space()='+']"),
    ]
    if not click_any(driver, plus_locators, timeout=2):
        raise RuntimeError("국가 추가(+) 버튼을 찾지 못했습니다.")

    option_locators: List[Locator] = [
        (By.XPATH, "//div[@role='option' and .//span[normalize-space()='대한민국(KR)']]"),
        (By.XPATH, "//div[contains(@class,'item') and .//span[normalize-space()='대한민국(KR)']]"),
        (By.XPATH, "//*[self::div or self::li][@role='option' and contains(., '대한민국(KR)')]"),
    ]
    if not click_any(driver, option_locators, timeout=2):
        raise RuntimeError("국가 선택에서 대한민국(KR)을 찾지 못했습니다.")

    WebDriverWait(driver, 3).until(
        EC.presence_of_element_located((By.NAME, "country.1.title"))
    )


def create_notice(driver: webdriver.Chrome, notice: Dict[str, str], dry_run: bool) -> None:
    title_locators: List[Locator] = [
        (By.NAME, "country.0.title"),
        (By.NAME, "title"),
        (By.XPATH, "//input[@name='country.0.title']"),
        (By.XPATH, "//label[contains(., '제목')]/following::input[1]"),
    ]

    if not has_any(driver, title_locators, timeout=1):
        click_notice_register_button(driver, timeout=3)


    content_locators: List[Locator] = [
        (By.NAME, "country.0.content"),
        (By.NAME, "content"),
        (By.XPATH, "//textarea[@name='country.0.content']"),
        (By.XPATH, "//label[contains(., '내용')]/following::textarea[1]"),
    ]

    if not has_any(driver, title_locators, timeout=1):
        if not click_any(
            driver,
            [
                (By.XPATH, "//button[contains(normalize-space(.), '공지사항 등록')]"),
                (By.XPATH, "//button[contains(normalize-space(.), '등록')]"),
            ],
            timeout=2,
        ):
            raise RuntimeError("공지사항 등록 폼을 열지 못했습니다.")

    if not fill_any(driver, title_locators, notice["title"]):
        raise RuntimeError("제목 입력에 실패했습니다.")
    if not fill_any(driver, content_locators, notice["content"]):
        raise RuntimeError("내용 입력에 실패했습니다.")

    ko_title = str(notice.get("ko_title", "")).strip()
    ko_content = str(notice.get("ko_content", "")).strip()
    if ko_title or ko_content:
        ensure_korean_country_fields(driver)
        ko_title_locators: List[Locator] = [
            (By.NAME, "country.1.title"),
            (By.XPATH, "//input[@name='country.1.title']"),
        ]
        ko_content_locators: List[Locator] = [
            (By.NAME, "country.1.content"),
            (By.XPATH, "//textarea[@name='country.1.content']"),
        ]
        if ko_title and not fill_any(driver, ko_title_locators, ko_title, timeout=2):
            raise RuntimeError("한글 제목 입력에 실패했습니다.")
        if ko_content and not fill_any(driver, ko_content_locators, ko_content, timeout=2):
            raise RuntimeError("한글 내용 입력에 실패했습니다.")

    image_content = str(notice.get("image_content", "")).strip()
    if image_content:
        textareas = driver.find_elements(By.NAME, "country.0.content")
        if len(textareas) >= 2:
            textareas[1].clear()
            textareas[1].send_keys(image_content)

    image_path = str(notice.get("image_path", "")).strip()
    if image_path:
        # OS 파일 선택창이 뜨지 않도록 업로드 버튼을 누르지 않고 file input에 경로를 직접 주입
        file_inputs = driver.find_elements(By.XPATH, "//input[@type='file' and not(@disabled)]")
        if not file_inputs:
            file_inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
        if not file_inputs:
            raise RuntimeError("이미지 첨부 입력칸(input[type='file'])을 찾지 못했습니다.")

        file_input = file_inputs[0]
        image_abspath = str(resolve_image_upload_path(image_path))
        driver.execute_script(
            "arguments[0].style.display='block';"
            "arguments[0].style.visibility='visible';"
            "arguments[0].style.opacity=1;",
            file_input,
        )
        file_input.send_keys(image_abspath)

    if notice.get("link_button_name"):
        fill_any(
            driver,
            [
                (By.NAME, "linkButtonName"),
                (By.XPATH, "//input[contains(@name, 'linkButtonName')]"),
            ],
            notice["link_button_name"],
            timeout=3,
        )
    if notice.get("link_url"):
        fill_any(
            driver,
            [
                (By.NAME, "linkUrl"),
                (By.XPATH, "//input[contains(@name, 'linkUrl')]"),
            ],
            notice["link_url"],
            timeout=3,
        )

    if dry_run:
        return

    if not click_any(
        driver,
        [
            (By.XPATH, "//button[contains(@class,'ui') and contains(@class,'positive') and normalize-space()='확인']"),
            (By.XPATH, "//button[contains(@class,'positive') and contains(normalize-space(.), '확인')]"),
            (By.XPATH, "//button[normalize-space()='확인']"),
        ],
        timeout=3,
    ):
        raise RuntimeError("확인 버튼 클릭에 실패했습니다.")
    time.sleep(0.2)


@dataclass
class ProjectConfig:
    enabled: bool
    name: str
    match: str
    url: str


def run_announcement(config: Dict[str, Any], log: Callable[[str], None]) -> None:
    driver = build_driver(config.get("headless", False))
    driver.set_page_load_timeout(30)
    failed: List[str] = []

    try:
        log("로그인 시작")
        login_console(driver, config["base_console_url"], config["email"], config["password"])
        log("로그인 완료")

        projects: List[ProjectConfig] = config["projects"]
        for idx, project in enumerate(projects, start=1):
            # 체크 해제된 행은 건너뜀
            if not project.enabled:
                continue
            # 이름/URL이 모두 비어 있으면 건너뜀
            if not project.name.strip() and not project.url.strip():
                continue
            label = project.name or f"row-{idx}"
            log(f"[{idx}/{len(projects)}] 프로젝트 처리: {label}")
            try:
                log("  - 프로젝트 열기")
                open_project(driver, config["base_console_url"], project.name, project.match, project.url)
                log("  - 프로젝트 열기 완료")
                log("  - 공지 페이지 열기")
                dismiss_update_popup(driver, max_repeat=4)
                open_notice_page(driver)
                log("  - 공지 페이지 열기 완료")
                log("  - 공지 작성")
                create_notice(driver, config["notice"], config["dry_run"])
                if config["dry_run"]:
                    log(f"[DRY RUN] 입력 완료: {label}")
                else:
                    log(f"[성공] 등록 완료: {label}")
            except Exception as exc:
                failed.append(label)
                current_url = ""
                try:
                    current_url = driver.current_url
                except Exception:
                    pass
                log(f"[실패] {label} -> {exc} (url={current_url})")

        if failed:
            raise RuntimeError("실패 프로젝트: " + ", ".join(failed))
    finally:
        driver.quit()
