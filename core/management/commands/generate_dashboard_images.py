import os
from django.core.management.base import BaseCommand
from django.conf import settings
from core.models import Menu
from PIL import Image, ImageDraw
import random

class Command(BaseCommand):
    help = '生成仪表板背景图片'

    def handle(self, *args, **options):
        # 确保目录存在
        dashboard_dir = os.path.join(settings.BASE_DIR, 'static', 'images', 'dashboard')
        if not os.path.exists(dashboard_dir):
            os.makedirs(dashboard_dir)
        
        # 获取AI影片創作(Home)菜单项的子菜单
        try:
            parent_menu = Menu.objects.get(title="AI影片創作(Home)")
            submenu_items = Menu.objects.filter(parent=parent_menu, is_active=True)
            submenu_titles = [item.title for item in submenu_items]
        except Menu.DoesNotExist:
            # 如果没有找到菜单项，使用默认项
            submenu_titles = [
                "短影音快速生成",
                "短影音模組化生成",
                "照片轉動畫生成",
                "故事影片生成"
            ]
        
        # 生成每个子菜单项的背景图
        for title in submenu_titles:
            self.generate_image(title, dashboard_dir)
            
        self.stdout.write(
            self.style.SUCCESS('Successfully generated dashboard images')
        )
    
    def generate_image(self, title, directory):
        # 创建图像
        width, height = 400, 200
        image = Image.new('RGB', (width, height), self.get_random_color())
        draw = ImageDraw.Draw(image)
        
        # 绘制一些随机的几何图形作为背景装饰
        for _ in range(20):
            x0 = random.randint(0, width)
            y0 = random.randint(0, height)
            x1 = random.randint(x0, width)
            y1 = random.randint(y0, height)
            draw.rectangle([x0, y0, x1, y1], fill=self.get_random_light_color(), outline=None)
        
        # 绘制文本
        # 由于我们没有特定字体，我们使用简单的文本绘制方法
        text_width = len(title) * 12  # 估算文本宽度
        text_height = 36  # 估算文本高度
        x = (width - text_width) / 2
        y = (height - text_height) / 2
        
        # 添加文本阴影
        draw.text((x+2, y+2), title, fill=(0, 0, 0))
        draw.text((x, y), title, fill=(255, 255, 255))
        
        # 保存图像
        filename = os.path.join(directory, f"{title}.jpg")
        image.save(filename, "JPEG", quality=85)
        
    def get_random_color(self):
        # 生成随机的深色背景
        r = random.randint(0, 100)
        g = random.randint(0, 100)
        b = random.randint(0, 100)
        return (r, g, b)
        
    def get_random_light_color(self):
        # 生成随机的浅色
        r = random.randint(150, 255)
        g = random.randint(150, 255)
        b = random.randint(150, 255)
        return (r, g, b)