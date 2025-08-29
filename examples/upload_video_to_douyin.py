import asyncio
import re
import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional

from conf import BASE_DIR
from uploader.douyin_uploader.main import douyin_setup, DouYinVideo
from utils.files_times import get_title_and_hashtags


class DouyinVideoUploader:
    def __init__(self, account_file: str):
        self.account_file = account_file
        self.videos_dir = Path(BASE_DIR) / "videos"
        
        # 从 config.json 加载设置
        self.config = self._load_config()
        self.original_declaration = self.config.get('original_declaration', False)
        self.default_publish_hour = 8  # 默认上午8点发布
        
    def _load_config(self) -> dict:
        """从 config.json 加载配置"""
        config_path = Path(BASE_DIR) / "config.json"
        if config_path.exists():
            with open(config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
        
    def extract_date_from_folder(self, folder_name: str) -> Optional[datetime]:
        """从文件夹名中提取日期"""
        # 匹配前6位数字作为日期 (YYMMDD)
        match = re.match(r'^(\d{6})', folder_name)
        if not match:
            return None
            
        date_str = match.group(1)
        try:
            # 将YYMMDD转换为datetime对象 (假设20xx年)
            year = 2000 + int(date_str[:2])
            month = int(date_str[2:4])
            day = int(date_str[4:6])
            return datetime(year, month, day)
        except (ValueError, IndexError):
            return None
    
    def get_video_info(self, folder_path: Path) -> Optional[Dict]:
        """获取视频文件夹中的视频、标题和封面信息"""
        video_files = list(folder_path.glob("*.mp4"))
        if not video_files:
            print(f"警告: 在 {folder_path} 中未找到视频文件")
            return None
            
        # 获取第一个视频文件
        video_file = video_files[0]
        
        # 查找文本文件 (标题和描述)
        txt_files = list(folder_path.glob("*.txt"))
        if txt_files:
            with open(txt_files[0], 'r', encoding='utf-8') as f:
                content = f.read().strip()
                # 第一行为标题，其余为描述和标签
                lines = [line.strip() for line in content.split('\n') if line.strip()]
                title = lines[0] if lines else video_file.stem
                description = '\n'.join(lines[1:]) if len(lines) > 1 else ""
        else:
            title = video_file.stem
            description = ""
            
        # 从描述中提取标签
        tags = []
        if description:
            # 匹配 #标签# 或 #标签 格式的标签
            tags = re.findall(r'#([^#\s]+)', description)
            # 移除描述中的标签
            description = re.sub(r'#[^#\s]+', '', description).strip()
            
        # 查找封面图片
        cover_files = list(folder_path.glob("*.jpg")) + list(folder_path.glob("*.jpeg")) + list(folder_path.glob("*.png"))
        cover_path = str(cover_files[0]) if cover_files else None
        
        return {
            'video_path': str(video_file),
            'title': title,
            'description': description,
            'tags': tags,
            'cover_path': cover_path
        }
    
    def get_sorted_video_folders(self) -> List[Tuple[datetime, Path]]:
        """获取按日期排序的视频文件夹"""
        dated_folders = []
        for folder in self.videos_dir.iterdir():
            if not folder.is_dir():
                continue
            date = self.extract_date_from_folder(folder.name)
            if date:
                dated_folders.append((date, folder))
        dated_folders.sort(key=lambda x: x[0])
        return dated_folders
    
    async def upload_all_videos(self):
        """上传所有视频"""
        print("开始扫描视频文件夹...")
        dated_folders = self.get_sorted_video_folders()
        
        if not dated_folders:
            print("未找到有效的视频文件夹！")
            print("请确保视频按日期命名的文件夹（如250701视频标题）放在videos目录下")
            print("每个文件夹内应包含：.mp4视频文件、.txt描述文件（可选）、.jpg/.jpeg/.png封面图（可选）")
            return
            
        print(f"\n找到 {len(dated_folders)} 个视频待上传，按日期排序:")
        for date, folder in dated_folders:
            print(f"- {date.strftime('%Y-%m-%d')}: {folder.name}")
            
        confirm = input("\n确认开始上传？(y/n): ")
        if confirm.lower() != 'y':
            print("上传已取消")
            return
            
        # 验证cookie
        print("\n正在验证抖音账号...")
        if not await douyin_setup(self.account_file, handle=True):
            print("错误: 抖音账号验证失败，请检查cookie")
            return
            
        # 处理每个视频
        success_count = 0
        for index, (date, folder) in enumerate(dated_folders, 1):
            video_info = self.get_video_info(folder)
            if not video_info:
                print(f"\n跳过无效视频文件夹: {folder.name}")
                continue
                
            try:
                print(f"\n=== 正在处理视频 ({index}/{len(dated_folders)}) ===")
                print(f"文件夹: {folder.name}")
                print(f"视频文件: {Path(video_info['video_path']).name}")
                print(f"标题: {video_info['title']}")
                if video_info['tags']:
                    print(f"标签: {', '.join(video_info['tags'])}")
                
                # 设置发布时间为第二天早上8点
                publish_time = (datetime.now() + timedelta(days=1)).replace(
                    hour=self.default_publish_hour, 
                    minute=0, 
                    second=0, 
                    microsecond=0
                ) + timedelta(minutes=5 * (index - 1))  # 每个视频间隔5分钟
                
                print(f"计划发布时间: {publish_time.strftime('%Y-%m-%d %H:%M')}")
                
                # 创建视频上传任务
                app = DouYinVideo(
                    title=video_info['title'],
                    file_path=video_info['video_path'],
                    tags=video_info['tags'],
                    publish_date=publish_time,
                    account_file=self.account_file,
                    thumbnail_path=video_info.get('cover_path')
                )
                
                # 执行上传
                await app.main()
                print(f"✅ 视频上传成功: {video_info['title']}")
                success_count += 1
                
            except Exception as e:
                print(f"❌ 处理视频 {folder.name} 时出错: {str(e)}")
                import traceback
                traceback.print_exc()
                continue
        
        print(f"\n上传完成！成功上传 {success_count}/{len(dated_folders)} 个视频")


async def main():
    # 账号配置文件路径
    account_file = str(BASE_DIR / "cookies" / "douyin_uploader" / "account.json")
    
    # 确保账号文件目录存在
    Path(account_file).parent.mkdir(parents=True, exist_ok=True)
    
    # 创建并运行上传器
    try:
        uploader = DouyinVideoUploader(account_file)
        await uploader.upload_all_videos()
    except Exception as e:
        print(f"发生错误: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
