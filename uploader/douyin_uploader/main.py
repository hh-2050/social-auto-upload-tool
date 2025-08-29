# -*- coding: utf-8 -*-
from datetime import datetime

from playwright.async_api import Playwright, async_playwright, Page
import os
import asyncio

from conf import LOCAL_CHROME_PATH
from utils.base_social_media import set_init_script
from utils.log import douyin_logger


async def cookie_auth(account_file):
    async with async_playwright() as playwright:
        try:
            # 使用非无头模式以便调试
            browser = await playwright.chromium.launch(
                headless=False,
                channel="chrome",
                args=[
                    '--disable-blink-features=AutomationControlled',
                    '--disable-infobars',
                    '--no-sandbox',
                    '--disable-setuid-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-accelerated-2d-canvas',
                    '--no-first-run',
                    '--no-zygote',
                    '--single-process',
                    '--disable-gpu',
                    '--disable-software-rasterizer',
                    '--disable-features=IsolateOrigins,site-per-process',
                    '--disable-web-security',
                    '--disable-blink-features=AutomationControlled',
                ],
                ignore_default_args=['--enable-automation']
            )

            # 创建上下文，模拟真实浏览器
            context = await browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                storage_state=account_file if os.path.exists(account_file) else None
            )

            # 添加初始化脚本
            context = await set_init_script(context)

            # 设置超时时间为2分钟
            context.set_default_timeout(120000)

            # 创建一个新的页面
            page = await context.new_page()

            # 访问指定的 URL
            print("[*] 正在访问抖音创作者中心...")
            await page.goto(
                "https://creator.douyin.com/creator-micro/content/upload",
                wait_until="domcontentloaded",
                timeout=120000
            )

            # 等待页面加载完成
            try:
                await page.wait_for_selector('body', state='attached', timeout=60000)
                print("[*] 页面加载完成，检查登录状态...")

                # 检查是否需要登录
                login_selectors = [
                    'text=手机号登录',
                    'text=扫码登录',
                    'button:has-text("登录"):visible',
                    '//*[contains(text(),"登录")]',
                    '.dy-account-adaptive--3PpeYxJT',  # 登录按钮的类名
                ]

                for selector in login_selectors:
                    if await page.locator(selector).count() > 0:
                        print("[!] 需要登录：检测到登录页面元素")
                        await page.screenshot(path='login_required.png')
                        return False

                # 检查是否成功进入上传页面
                upload_indicators = [
                    'text=发布视频',
                    'text=上传视频',
                    '//*[contains(text(),"上传视频")]',
                    '.upload-btn',
                ]

                for indicator in upload_indicators:
                    if await page.locator(indicator).count() > 0:
                        print("[+] 成功进入上传页面，cookie 有效")
                        return True

                # 如果既没有登录页面元素，也没有上传页面元素，可能是其他情况
                print("[!] 无法确定页面状态，保存截图供检查...")
                await page.screenshot(path='unknown_page.png')
                return False

            except Exception as e:
                print(f"[!] 检查登录状态时出错: {str(e)}")
                await page.screenshot(path='error_checking_login.png')
                return False

        except Exception as e:
            print(f"[!] 访问抖音创作者中心出错: {str(e)}")
            return False

        finally:
            try:
                await context.close()
                await browser.close()
            except:
                pass


async def douyin_setup(account_file, handle=False):
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            # Todo alert message
            return False
        douyin_logger.info('[+] cookie文件不存在或已失效，即将自动打开浏览器，请扫码登录，登陆后会自动生成cookie文件')
        await douyin_cookie_gen(account_file)
    return True


async def douyin_cookie_gen(account_file):
    async with async_playwright() as playwright:
        options = {
            'headless': False,
            'channel': 'chrome'
        }
        # Make sure to run headed.
        browser = await playwright.chromium.launch(**options)
        # Setup context however you like.
        context = await browser.new_context()  # Pass any options
        context = await set_init_script(context)
        # Pause the page, and start recording manually.
        page = await context.new_page()
        await page.goto("https://creator.douyin.com/")
        await page.pause()
        # 点击调试器的继续，保存cookie
        await context.storage_state(path=account_file)


class DouYinVideo(object):
    def __init__(self, title, file_path, tags, publish_date: datetime, account_file, thumbnail_path=None):
        self.title = title  # 视频标题
        self.file_path = file_path
        self.tags = tags
        self.publish_date = publish_date
        self.account_file = account_file
        self.date_format = '%Y年%m月%d日 %H:%M'
        self.local_executable_path = LOCAL_CHROME_PATH
        self.thumbnail_path = thumbnail_path

    async def set_schedule_time_douyin(self, page, publish_date):
        # 选择包含特定文本内容的 label 元素
        label_element = page.locator("[class^='radio']:has-text('定时发布')")
        # 在选中的 label 元素下点击 checkbox
        await label_element.click()
        await asyncio.sleep(1)
        publish_date_hour = publish_date.strftime("%Y-%m-%d %H:%M")

        await asyncio.sleep(1)
        await page.locator('.semi-input[placeholder="日期和时间"]').click()
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.type(str(publish_date_hour))
        await page.keyboard.press("Enter")

        await asyncio.sleep(1)

    async def handle_upload_error(self, page):
        douyin_logger.info('视频出错了，重新上传中')
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def upload(self, playwright: Playwright, max_retries: int = 2) -> bool:
        """上传视频到抖音，支持重试机制

        Args:
            playwright: Playwright 实例
            max_retries: 最大重试次数

        Returns:
            bool: 上传是否成功
        """
        attempt = 0
        browser = None
        context = None

        while attempt < max_retries:
            attempt += 1
            douyin_logger.info(f'[+] 开始第 {attempt} 次上传尝试...')

            try:
                # 使用 Chrome 浏览器启动一个浏览器实例
                if self.local_executable_path:
                    browser = await playwright.chromium.launch(
                        headless=False, 
                        executable_path=self.local_executable_path, 
                        channel="chrome"  # 使用 Chrome 浏览器
                    )
                else:
                    browser = await playwright.chromium.launch(
                        headless=False, 
                        channel="chrome"  # 使用 Chrome 浏览器
                    )

                # 创建一个浏览器上下文，使用指定的 cookie 文件
                context = await browser.new_context(storage_state=str(self.account_file))
                context = await set_init_script(context)
                context.set_default_timeout(120000)  # 设置默认超时为2分钟

                # 创建一个新的页面
                page = await context.new_page()

                # 访问上传页面
                await page.goto(
                    "https://creator.douyin.com/creator-micro/content/upload",
                    wait_until="domcontentloaded",
                    timeout=120000
                )

                douyin_logger.info(f'[+] 正在上传 - {self.title}')
                
                # 等待页面完全加载
                await page.wait_for_load_state('networkidle')
                await asyncio.sleep(2)  # 额外等待确保页面完全加载

                # 调试：保存当前页面HTML
                page_html = await page.content()
                with open('upload_page.html', 'w', encoding='utf-8') as f:
                    f.write(page_html)
                douyin_logger.info("  [*] 已保存上传页面HTML到 upload_page.html")

                # 尝试多种文件上传方式
                file_uploaded = await self._try_upload_methods(page)
                
                if not file_uploaded:
                    # 最后的尝试：使用键盘快捷键触发文件选择
                    file_uploaded = await self._try_keyboard_shortcut_upload(page)

                if not file_uploaded:
                    try:
                        # 如果所有选择器都失败，尝试通过点击上传按钮触发文件选择
                        # 尝试点击任何看起来像上传按钮的元素
                        upload_buttons = [
                            "div:has(> div > div > span:has-text('上传视频'))",
                            "button:has-text('上传视频')",
                            "div[class*='upload-btn']",
                            "div[role='button']:has-text('上传')",
                            "button:has(> span:has-text('上传'))"
                        ]

                        for btn_selector in upload_buttons:
                            try:
                                if await page.locator(btn_selector).count() > 0:
                                    await page.locator(btn_selector).click()
                                    douyin_logger.info(f"  [*] 点击了上传按钮: {btn_selector}")
                                    await asyncio.sleep(2)  # 等待文件选择对话框

                                    # 尝试直接设置文件
                                    file_inputs = await page.query_selector_all("input[type='file']")
                                    for file_input in file_inputs:
                                        try:
                                            await file_input.set_input_files(self.file_path)
                                            douyin_logger.info("  [*] 通过文件输入框设置视频成功")
                                            file_uploaded = True
                                            break
                                        except Exception as e:
                                            douyin_logger.debug(f"  [*] 文件输入框设置失败: {str(e)}")
                                            continue

                                    if file_uploaded:
                                        break

                            except Exception as e:
                                douyin_logger.debug(f"  [*] 点击上传按钮失败: {str(e)}")
                                continue

                        # 最后的尝试：使用键盘快捷键触发文件选择
                        if not file_uploaded:
                            try:
                                await page.keyboard.press("Control+O")  # 在Windows/Linux上打开文件对话框
                                await asyncio.sleep(1)
                                await page.keyboard.type(str(self.file_path))
                                await page.keyboard.press("Enter")
                                douyin_logger.info("  [*] 使用键盘快捷键触发文件选择")
                                file_uploaded = True
                            except Exception as e:
                                douyin_logger.debug(f"  [*] 键盘快捷键方式失败: {str(e)}")

                    except Exception as e:
                        douyin_logger.debug(f"  [*] 上传按钮处理过程中出错: {str(e)}")

                if not file_uploaded:
                    # 获取页面HTML用于调试
                    page_html = await page.content()
                    with open('page_debug.html', 'w', encoding='utf-8') as f:
                        f.write(page_html)
                    raise Exception("无法定位到可用的文件上传输入框，请检查页面结构是否已更改")

                douyin_logger.info("  [*] 视频文件已选择")

                # 等待进入发布页面
                publish_page_loaded = False
                publish_page_urls = [
                    "https://creator.douyin.com/creator-micro/content/publish?enter_from=publish_page",
                    "https://creator.douyin.com/creator-micro/content/post/video?enter_from=publish_page"
                ]

                try:
                    # 等待任一发布页面URL加载
                    await page.wait_for_url(
                        lambda url: any(p in url for p in publish_page_urls),
                        timeout=60000,
                        wait_until="domcontentloaded"
                    )
                    douyin_logger.info("  [*] 成功进入发布页面")
                    publish_page_loaded = True
                except Exception as e:
                    douyin_logger.error(f"  [!] 进入发布页面超时: {str(e)}")
                    # Screenshot disabled as per user request
                    raise

                if not publish_page_loaded:
                    raise Exception("无法加载发布页面")

                # 等待页面元素加载
                try:
                    await page.wait_for_load_state("networkidle", timeout=30000)
                    await asyncio.sleep(2)  # 额外等待2秒确保页面完全加载
                except Exception as e:
                    douyin_logger.warning(f"  [!] 页面加载状态检查超时: {str(e)}")

                # 填写标题
                douyin_logger.info("  [*] 正在填写标题...")
                title_filled = False
                title_selectors = [
                    "//label[contains(text(),'作品标题')]/following-sibling::div//input",
                    ".notranslate",
                    "//*[contains(text(),'作品标题')]/ancestor::div[contains(@class,'semi-form-field')]//input"
                ]

                for selector in title_selectors:
                    try:
                        if await page.locator(selector).count() > 0:
                            title_input = page.locator(selector).first
                            await title_input.click()
                            await page.keyboard.press("Control+KeyA")
                            await page.keyboard.press("Delete")
                            await title_input.type(self.title[:30], delay=100)
                            title_filled = True
                            douyin_logger.info(f"  [*] 标题已填写: {self.title[:30]}")
                            break
                    except Exception as e:
                        continue

                if not title_filled:
                    douyin_logger.warning("  [!] 无法定位标题输入框，尝试备选方案")
                    try:
                        await page.keyboard.press("Tab")  # 尝试切换到标题输入框
                        await page.keyboard.press("Control+KeyA")
                        await page.keyboard.press("Delete")
                        await page.keyboard.type(self.title[:30], delay=100)
                        title_filled = True
                    except Exception as e:
                        douyin_logger.error(f"  [!] 备选标题填写方案失败: {str(e)}")
                        raise Exception("无法填写标题")

                # 填写话题标签
                if self.tags:
                    douyin_logger.info(f"  [*] 正在添加 {len(self.tags)} 个话题标签...")
                    try:
                        # 尝试多种可能的话题输入框选择器
                        tag_input_selectors = [
                            ".zone-container",
                            "//*[contains(text(),'添加话题')]/following-sibling::div//input",
                            "input[placeholder*='话题']"
                        ]

                        tag_input_found = False
                        for selector in tag_input_selectors:
                            if await page.locator(selector).count() > 0:
                                tag_input = page.locator(selector).first
                                for tag in self.tags[:5]:  # 最多添加5个话题
                                    try:
                                        await tag_input.click()
                                        await tag_input.type(f"#{tag} ", delay=100)
                                        await asyncio.sleep(0.5)  # 等待话题选择
                                        await page.keyboard.press("Enter")  # 确认选择
                                        await asyncio.sleep(0.5)
                                    except Exception as e:
                                        douyin_logger.warning(f"  [!] 添加话题 '{tag}' 失败: {str(e)}"
                                        )
                                tag_input_found = True
                                break

                        if not tag_input_found:
                            douyin_logger.warning("  [!] 无法定位话题输入框，跳过添加话题")
                    except Exception as e:
                        douyin_logger.error(f"  [!] 添加话题时出错: {str(e)}")
                        # 不因为话题添加失败而终止上传

                # 等待视频上传完成
                upload_complete = False
                retry_count = 0
                max_upload_retries = 30  # 最多等待5分钟 (30 * 10秒)

                douyin_logger.info("  [*] 正在等待视频上传完成...")

                while not upload_complete and retry_count < max_upload_retries:
                    try:
                        # 检查上传是否完成
                        if await page.locator("div.progress-div div:has-text('上传完成')").count() > 0:
                            douyin_logger.success("  [+] 视频上传完成")
                            upload_complete = True
                            break

                        # 检查上传失败情况
                        if await page.locator('div.progress-div > div:has-text("上传失败")').count() > 0:
                            douyin_logger.error("  [!] 视频上传失败，准备重试...")
                            await self.handle_upload_error(page)
                            await asyncio.sleep(5)  # 等待重试上传

                        # 检查重新上传按钮（表示上传完成）
                        if await page.locator('[class^="long-card"] div:has-text("重新上传")').count() > 0:
                            douyin_logger.success("  [+] 视频上传完成（检测到重新上传按钮）")
                            upload_complete = True
                            break

                        # 检查进度条
                        progress_text = await page.locator('div.progress-div').inner_text()
                        if "%" in progress_text:
                            douyin_logger.info(f"  [*] 上传进度: {progress_text.strip()}")

                        await asyncio.sleep(10)  # 每10秒检查一次
                        retry_count += 1

                    except Exception as e:
                        douyin_logger.warning(f"  [!] 检查上传状态时出错: {str(e)}")
                        await asyncio.sleep(5)
                        retry_count += 1

                if not upload_complete:
                    raise Exception("视频上传超时")

                # 上传封面图片
                if self.thumbnail_path and os.path.exists(self.thumbnail_path):
                    await self.set_thumbnail(page, self.thumbnail_path)
                else:
                    douyin_logger.warning("  [!] 未找到封面图片，跳过设置封面")

                # 设置位置（可选）
                try:
                    await self.set_location(page, "杭州市")
                except Exception as e:
                    douyin_logger.warning(f"  [!] 设置位置失败: {str(e)}")

                # 处理第三方平台同步（如头条/西瓜）
                third_party_selector = '[class^="info"] > [class^="first-part"] div div.semi-switch'
                if await page.locator(third_party_selector).count() > 0:
                    try:
                        switch = page.locator(third_party_selector)
                        switch_class = await switch.get_attribute('class')
                        if 'semi-switch-checked' not in switch_class:
                            await switch.click()
                            douyin_logger.info("  [*] 已关闭第三方平台同步")
                    except Exception as e:
                        douyin_logger.warning(f"  [!] 处理第三方平台同步失败: {str(e)}")

                # 设置定时发布
                if self.publish_date and self.publish_date != 0:
                    try:
                        await self.set_schedule_time_douyin(page, self.publish_date)
                        douyin_logger.info(f"  [*] 已设置定时发布时间: {self.publish_date}")
                    except Exception as e:
                        douyin_logger.error(f"  [!] 设置定时发布失败: {str(e)}")
                        raise

                # 点击发布按钮
                publish_button = page.get_by_role('button', name="发布", exact=True).first
                if await publish_button.count() == 0:
                    publish_button = page.locator("button:has-text('发布')").first

                if await publish_button.count() > 0:
                    await publish_button.click()
                    douyin_logger.info("  [*] 已点击发布按钮，等待发布完成...")

                    # 等待发布完成
                    publish_success = False
                    for _ in range(30):  # 最多等待30秒
                        if "creator-micro/content/manage" in page.url:
                            douyin_logger.success("  [+] 视频发布成功！")
                            publish_success = True
                            break
                        await asyncio.sleep(1)

                    if not publish_success:
                        raise Exception("发布超时，请检查是否发布成功")
                else:
                    raise Exception("找不到发布按钮")

                # 保存更新后的cookies
                await context.storage_state(path=str(self.account_file))
                douyin_logger.success("  [+] Cookie 已更新")

                # 上传成功，返回True
                return True

            except Exception as e:
                douyin_logger.error(f"  [!] 第 {attempt} 次上传失败: {str(e)}")

                # Screenshot disabled as per user request

                # 关闭当前上下文和浏览器实例
                if context:
                    await context.close()
                if browser:
                    await browser.close()

                # 如果是最后一次尝试，则失败
                if attempt >= max_retries:
                    douyin_logger.error(f"  [!] 已达到最大重试次数 ({max_retries})，上传失败")
                    return False

                # 等待一段时间后重试
                retry_delay = min(30, 5 * attempt)  # 最多等待30秒
                douyin_logger.info(f"  [*] 等待 {retry_delay} 秒后重试...")
                await asyncio.sleep(retry_delay)

        return False

    async def _try_upload_methods(self, page) -> bool:
        """尝试多种文件上传方法"""
        # 等待上传区域加载
        upload_selectors = [
            "input[type='file']:not([style*='none'])",  # 可见的文件输入
            "div.upload-btn input[type='file']",  # 上传按钮内的文件输入
            "div[class*='upload'] input[type='file']",  # 上传区域的文件输入
            "input[accept*='video']",  # 接受视频的输入
            "input[type='file']"  # 任何文件输入
        ]

        for selector in upload_selectors:
            try:
                # 等待元素可交互
                await page.wait_for_selector(selector, state="attached", timeout=5000)
                douyin_logger.info(f"  [*] 尝试使用选择器: {selector}")

                # 确保元素在视口中
                await page.locator(selector).scroll_into_view_if_needed()
                await asyncio.sleep(1)  # 等待滚动完成

                # 检查元素是否可见且可交互
                is_visible = await page.locator(selector).is_visible()
                is_hidden = await page.locator(selector).evaluate('el => el.offsetParent === null')

                if is_visible and not is_hidden:
                    # 使用evaluate点击确保元素可交互
                    await page.locator(selector).evaluate('el => el.style.display = "block"')
                    await page.locator(selector).evaluate('el => el.style.visibility = "visible"')
                    await page.locator(selector).evaluate('el => el.style.opacity = "1"')
                    await asyncio.sleep(1)  # 等待样式应用

                    # 设置文件
                    await page.locator(selector).set_input_files(self.file_path)
                    douyin_logger.info(f"  [*] 使用选择器 '{selector}' 成功选择视频文件")
                    
                    # 检查是否上传成功
                    try:
                        await page.wait_for_selector("div.upload-success", timeout=10000)
                        douyin_logger.info("  [*] 视频上传成功")
                        return True
                    except:
                        douyin_logger.warning("  [!] 视频上传状态未知，继续执行...")
                        return True

            except Exception as e:
                douyin_logger.debug(f"  [*] 选择器 '{selector}' 失败: {str(e)}")
                continue
                
        return False
        
    async def _try_keyboard_shortcut_upload(self, page) -> bool:
        """尝试使用键盘快捷键上传文件"""
        try:
            douyin_logger.info("  [*] 尝试使用键盘快捷键上传...")
            # 点击页面确保焦点
            await page.mouse.click(100, 100)
            await asyncio.sleep(1)
            
            # 使用键盘快捷键打开文件选择对话框
            await page.keyboard.press("Control+O")
            await asyncio.sleep(2)  # 等待文件对话框打开
            
            # 输入文件路径并确认
            await page.keyboard.type(str(self.file_path))
            await asyncio.sleep(1)
            await page.keyboard.press("Enter")
            douyin_logger.info("  [*] 已发送文件路径，等待上传完成...")
            
            # 等待上传完成
            try:
                await page.wait_for_selector("div.upload-success", timeout=30000)
                douyin_logger.info("  [*] 视频上传成功")
                return True
            except:
                douyin_logger.warning("  [!] 上传状态未知，继续执行...")
                return True
                
        except Exception as e:
            douyin_logger.error(f"  [!] 键盘快捷键上传失败: {str(e)}")
            return False

    async def set_thumbnail(self, page: Page, thumbnail_path: str):
        if not thumbnail_path or not os.path.exists(thumbnail_path):
            douyin_logger.warning(f"  [!] 封面图片不存在: {thumbnail_path}")
            return

        try:
            douyin_logger.info("  [-] 开始设置封面图片...")

            # 点击选择封面按钮
            try:
                await page.click('text="选择封面"', timeout=10000)
                douyin_logger.info("  [*] 已点击'选择封面'按钮")
            except Exception as e:
                douyin_logger.error(f"  [!] 点击'选择封面'按钮失败: {str(e)}")
                await page.screenshot(path='cover_click_error.png')
                return

            # 等待封面设置弹窗出现
            try:
                await page.wait_for_selector("div.semi-modal-content:visible", timeout=10000)
                douyin_logger.info("  [*] 封面设置弹窗已打开")
            except Exception as e:
                douyin_logger.error(f"  [!] 等待封面设置弹窗超时: {str(e)}")
                await page.screenshot(path='cover_modal_timeout.png')
                return

            # 点击设置竖封面
            try:
                await page.click('text="设置竖封面"', timeout=10000)
                douyin_logger.info("  [*] 已点击'设置竖封面'")
                await page.wait_for_timeout(2000)  # 等待封面设置界面加载
            except Exception as e:
                douyin_logger.warning(f"  [!] 点击'设置竖封面'失败，尝试继续: {str(e)}")

            # 上传封面图片
            try:
                # 尝试多种可能的上传区域选择器
                upload_selectors = [
                    "div[class^='semi-upload'] input[type='file']",
                    ".semi-upload input[type='file']",
                    "input[type='file']",
                    "div.upload-area input[type='file']"
                ]

                file_uploaded = False
                for selector in upload_selectors:
                    try:
                        if await page.locator(selector).count() > 0:
                            await page.locator(selector).set_input_files(thumbnail_path)
                            douyin_logger.info(f"  [*] 已选择封面图片: {os.path.basename(thumbnail_path)}")
                            file_uploaded = True
                            break
                    except Exception as e:
                        continue

                if not file_uploaded:
                    raise Exception("找不到可用的文件上传区域")

                # 等待上传完成 - 检查封面缩略图或上传完成提示
                try:
                    # 等待封面缩略图出现或上传完成提示
                    await page.wait_for_selector("div.cover-image, img.cover-image, div.cover-preview, .upload-success", 
                                              state="visible", timeout=15000)
                    douyin_logger.info("  [+] 封面图片上传成功")
                except Exception as e:
                    douyin_logger.warning(f"  [!] 等待封面图片上传完成超时: {str(e)}")

                # 点击完成按钮
                try:
                    # 尝试多种可能的完成按钮选择器
                    finish_buttons = [
                        "div[class^='extractFooter'] button:visible:has-text('完成')",
                        "button:has-text('完成')",
                        "div[class^='footer'] button:has-text('完成')",
                        "div[class^='confirmBtn']:has-text('完成')"
                    ]

                    for btn_selector in finish_buttons:
                        if await page.locator(btn_selector).count() > 0:
                            await page.locator(btn_selector).click()
                            douyin_logger.info("  [*] 已点击'完成'按钮")
                            break

                    # 等待封面设置弹窗关闭
                    await page.wait_for_selector("div.semi-modal-content:not(:visible)", timeout=10000)

                except Exception as e:
                    douyin_logger.warning(f"  [!] 点击完成按钮失败: {str(e)}")
                    # 尝试关闭弹窗
                    try:
                        close_btn = page.locator("button.semi-modal-close")
                        if await close_btn.count() > 0:
                            await close_btn.click()
                    except:
                        pass

            except Exception as e:
                douyin_logger.error(f"  [!] 上传封面图片失败: {str(e)}")
                await page.screenshot(path='cover_upload_error.png')

        except Exception as e:
            douyin_logger.error(f"  [!] 设置封面过程中发生错误: {str(e)}")
            await page.screenshot(path='cover_setting_error.png')
        finally:
            # 确保弹窗已关闭
            try:
                if await page.locator("div.semi-modal-content:visible").count() > 0:
                    close_btn = page.locator("button.semi-modal-close")
                    if await close_btn.count() > 0:
                        await close_btn.click()
            except:
                pass

    async def set_location(self, page: Page, location: str = "杭州市"):
        # todo supoort location later
        # await page.get_by_text('添加标签').locator("..").locator("..").locator("xpath=following-sibling::div").locator(
        #     "div.semi-select-single").nth(0).click()
        await page.locator('div.semi-select span:has-text("输入地理位置")').click()
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(2000)
        await page.keyboard.type(location)
        await page.wait_for_selector('div[role="listbox"] [role="option"]', timeout=5000)
        await page.locator('div[role="listbox"] [role="option"]').first.click()

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)


