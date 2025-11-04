#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram截图机器人
功能：接收用户指令，返回指定显示器的截图
支持多显示器环境，可选择特定显示器进行截图
支持 Windows 和 macOS
"""

import asyncio
import logging
import os
import sys
import platform
import re
from datetime import datetime
from typing import Optional

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from PIL import Image, ImageDraw, ImageFont
import pyautogui
import subprocess
import tempfile
import threading
import time
import json

# 检测操作系统
IS_WINDOWS = platform.system() == 'Windows'
IS_MACOS = platform.system() == 'Darwin'

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('telegram_bot.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Windows 平台专用库
if IS_WINDOWS:
    try:
        import mss
        MSS_AVAILABLE = True
    except ImportError:
        MSS_AVAILABLE = False
        logger.warning("mss 库未安装，Windows 多显示器支持可能受限。建议安装: pip install mss")
    try:
        import win32api
        import win32con
        WIN32_AVAILABLE = True
    except ImportError:
        WIN32_AVAILABLE = False
        logger.debug("win32api 未安装，将使用其他方法检测显示器")
else:
    MSS_AVAILABLE = False
    WIN32_AVAILABLE = False

# Telegram Bot Token - 请替换为你的实际 Token
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"

# 白名单用户ID - 请替换为实际的 Telegram 用户 ID
ALLOWED_USERS = [
    123456789,  # 用户1
    987654321   # 用户2
]

# 创建机器人实例
bot = telebot.TeleBot(BOT_TOKEN)

# 截图并发锁，避免并行截图导致冲突
capture_lock = threading.Lock()

# 安全发送/编辑封装，避免因Telegram API异常导致线程退出
def safe_reply(message, text, **kwargs):
    try:
        return bot.reply_to(message, text, **kwargs)
    except Exception as e:
        logger.error(f"safe_reply 失败: {e}")
        return None

def safe_send_message(chat_id, text, **kwargs):
    try:
        return bot.send_message(chat_id, text, **kwargs)
    except Exception as e:
        logger.error(f"safe_send_message 失败: {e}")
        return None

def safe_send_photo(chat_id, photo, **kwargs):
    try:
        return bot.send_photo(chat_id, photo, **kwargs)
    except Exception as e:
        logger.error(f"safe_send_photo 失败: {e}")
        return None

def safe_edit_message_text(text, chat_id, message_id, **kwargs):
    try:
        return bot.edit_message_text(text, chat_id, message_id, **kwargs)
    except Exception as e:
        logger.error(f"safe_edit_message_text 失败: {e}")
        # 退化为发送新消息，避免UI卡死
        try:
            bot.send_message(chat_id, text, **kwargs)
        except Exception as e2:
            logger.error(f"fallback send_message 也失败: {e2}")
        return None

class ScreenshotManager:
    """截图管理器 - 支持 Windows 和 macOS"""
    
    def __init__(self):
        self.platform = platform.system()
        logger.info(f"检测到操作系统: {self.platform}")
        self.displays = self._get_displays()
        logger.info(f"检测到 {len(self.displays)} 个显示器")
        for i, display in enumerate(self.displays):
            logger.info(f"显示器 {i}: {display['width']}x{display['height']} at ({display['x']}, {display['y']})")
            # 测试每个显示器是否可以截图
            if self._test_display_capture(i):
                logger.info(f"显示器 {i} 截图测试通过")
            else:
                logger.warning(f"显示器 {i} 截图测试失败")
    
    def _get_displays(self):
        """获取所有显示器信息 - 跨平台支持"""
        displays = []
        try:
            if IS_WINDOWS:
                # Windows 平台
                displays = self._get_displays_windows()
            elif IS_MACOS:
                # macOS 平台
                displays = self._get_displays_macos()
            else:
                # Linux 或其他平台，使用 pyautogui
                logger.warning(f"未完全支持的操作系统: {self.platform}，使用 pyautogui 作为备用")
                displays = self._get_displays_from_pyautogui()
            
            if not displays:
                # 如果所有方法都失败，回退到pyautogui
                logger.warning("所有方法获取显示器信息失败，回退到pyautogui")
                displays = self._get_displays_from_pyautogui()
            
            # 如果只检测到一个显示器，尝试手动配置（可选）
            if len(displays) == 1:
                logger.info("只检测到一个显示器")
                
        except Exception as e:
            logger.error(f"获取显示器信息失败: {e}")
            # 使用 pyautogui 作为最后的备用方案
            displays = self._get_displays_from_pyautogui()
        
        return displays
    
    def _get_displays_windows(self):
        """Windows 平台获取显示器信息"""
        displays = []
        
        # 方法1：优先使用 mss 库（推荐，支持多显示器）
        if MSS_AVAILABLE:
            displays = self._get_displays_with_mss()
            if displays:
                return displays
        
        # 方法2：使用 Windows API (win32api)
        if WIN32_AVAILABLE:
            displays = self._get_displays_with_win32()
            if displays:
                return displays
        
        # 方法3：使用 pyautogui（备用方案）
        displays = self._get_displays_from_pyautogui()
        
        return displays
    
    def _get_displays_macos(self):
        """macOS 平台获取显示器信息"""
        displays = []
        
        # 方法1：尝试使用displayplacer命令（如果可用）
        displays = self._get_displays_with_displayplacer()
        if displays:
            return displays
        
        # 方法2：使用system_profiler命令
        displays = self._get_displays_with_system_profiler()
        if displays:
            return displays
        
        # 方法3：使用ioreg命令
        displays = self._get_displays_with_ioreg()
        if displays:
            return displays
        
        return displays
    
    def _get_displays_with_displayplacer(self):
        """使用displayplacer命令获取显示器信息"""
        displays = []
        try:
            cmd = ['displayplacer', 'list']
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode == 0:
                logger.info("使用displayplacer获取显示器信息")
                lines = result.stdout.strip().split('\n')
                
                for line in lines:
                    if 'Persistent screen id:' in line:
                        # 解析显示器信息
                        # 格式示例: "Persistent screen id: 12345678-1234-1234-1234-123456789012 (1920x1080+0+0)"
                        import re
                        match = re.search(r'(\d+x\d+)\+(\d+)\+(\d+)', line)
                        if match:
                            resolution, x, y = match.groups()
                            width, height = map(int, resolution.split('x'))
                            x, y = int(x), int(y)
                            
                            displays.append({
                                'id': len(displays),
                                'x': x,
                                'y': y,
                                'width': width,
                                'height': height
                            })
                            
                            logger.info(f"displayplacer检测到显示器: {width}x{height} at ({x}, {y})")
                
        except Exception as e:
            logger.debug(f"displayplacer命令失败: {e}")
        
        return displays
    
    def _get_displays_with_system_profiler(self):
        """使用system_profiler命令获取显示器信息"""
        displays = []
        try:
            # 使用system_profiler命令获取显示器信息
            cmd = ['system_profiler', 'SPDisplaysDataType', '-json']
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode == 0:
                data = json.loads(result.stdout)
                logger.info("使用system_profiler获取系统显示器信息")
                
                # 解析显示器信息
                if 'SPDisplaysDataType' in data:
                    for display_group in data['SPDisplaysDataType']:
                        if 'spdisplays_ndrvs' in display_group:
                            for display in display_group['spdisplays_ndrvs']:
                                if 'spdisplays_resolution' in display:
                                    resolution = display['spdisplays_resolution']
                                    logger.info(f"原始分辨率字符串: {resolution}")
                                    
                                    # 解析分辨率字符串，如 "1920 x 1080" 或 "1920 x 2160 @ 100.00Hz"
                                    if ' x ' in resolution:
                                        # 移除刷新率信息（如 @ 100.00Hz）
                                        resolution_clean = resolution.split(' @ ')[0].strip()
                                        width, height = resolution_clean.split(' x ')
                                        width = int(width.strip())
                                        height = int(height.strip())
                                        
                                        logger.info(f"解析后的分辨率: {width}x{height}")
                                        
                                        # 根据你的实际配置设置位置
                                        if len(displays) == 0:
                                            # 主显示器
                                            displays.append({
                                                'id': 0,
                                                'x': 0,
                                                'y': 0,
                                                'width': width,
                                                'height': height
                                            })
                                        else:
                                            # 副显示器（在右边）
                                            displays.append({
                                                'id': len(displays),
                                                'x': displays[0]['width'],  # 在主显示器右边
                                                'y': 0,  # 顶部对齐
                                                'width': width,
                                                'height': height
                                            })
                                        
                                        logger.info(f"system_profiler检测到显示器: {width}x{height}")
                
        except Exception as e:
            logger.error(f"system_profiler命令获取显示器信息失败: {e}")
        
        return displays
    
    def _get_displays_with_ioreg(self):
        """使用ioreg命令获取显示器信息"""
        displays = []
        try:
            cmd = ['ioreg', '-l', '-w', '0', '-r']
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode == 0:
                logger.info("使用ioreg获取显示器信息")
                # 这里可以添加ioreg的解析逻辑
                # 由于ioreg输出比较复杂，暂时跳过
                
        except Exception as e:
            logger.debug(f"ioreg命令失败: {e}")
        
        return displays
    
    def _get_displays_with_mss(self):
        """使用 mss 库获取 Windows 显示器信息（推荐方法）"""
        displays = []
        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                logger.info(f"mss 检测到 {len(monitors) - 1} 个显示器（第一个是全部显示器）")
                
                # monitors[0] 是所有显示器的总区域，跳过它
                for i, monitor in enumerate(monitors[1:], 0):
                    displays.append({
                        'id': i,
                        'x': monitor['left'],
                        'y': monitor['top'],
                        'width': monitor['width'],
                        'height': monitor['height']
                    })
                    logger.info(f"mss检测到显示器 {i}: {monitor['width']}x{monitor['height']} at ({monitor['left']}, {monitor['top']})")
                
        except Exception as e:
            logger.error(f"mss获取显示器信息失败: {e}")
        
        return displays
    
    def _get_displays_with_win32(self):
        """使用 Windows API 获取显示器信息"""
        displays = []
        try:
            # 使用 win32gui.EnumDisplayMonitors 枚举所有显示器
            import win32gui
            
            def callback(hmonitor, hdc, rect, data):
                """显示器枚举回调函数"""
                monitor_info = win32gui.GetMonitorInfo(hmonitor)
                monitor_area = monitor_info['Monitor']
                
                displays.append({
                    'id': len(displays),
                    'x': monitor_area[0],
                    'y': monitor_area[1],
                    'width': monitor_area[2] - monitor_area[0],
                    'height': monitor_area[3] - monitor_area[1]
                })
                logger.info(f"win32检测到显示器 {len(displays)-1}: {displays[-1]['width']}x{displays[-1]['height']} at ({displays[-1]['x']}, {displays[-1]['y']})")
                return True
            
            # 枚举所有显示器
            win32gui.EnumDisplayMonitors(None, None, callback, None)
            
        except ImportError:
            # win32gui 可能不可用
            logger.debug("win32gui 不可用，跳过 win32 方法")
        except Exception as e:
            logger.error(f"win32获取显示器信息失败: {e}")
        
        return displays
    
    def _get_displays_from_pyautogui(self):
        """使用pyautogui获取显示器信息（备用方案）"""
        displays = []
        try:
            # 使用pyautogui获取屏幕信息
            screen_size = pyautogui.size()
            logger.info(f"pyautogui主屏幕尺寸: {screen_size.width}x{screen_size.height}")
            
            # 主显示器
            displays.append({
                'id': 0,
                'x': 0,
                'y': 0,
                'width': screen_size.width,
                'height': screen_size.height
            })
            
        except Exception as e:
            logger.error(f"pyautogui获取显示器信息失败: {e}")
        
        return displays
    
    def _get_displays_manual_config(self):
        """手动配置显示器信息（最后的备用方案）"""
        displays = []
        
        # 根据你的实际配置手动设置
        # 主显示器：1920x2160
        displays.append({
            'id': 0,
            'x': 0,
            'y': 0,
            'width': 1920,
            'height': 2160
        })
        
        # 副显示器：1920x1080，在右边
        displays.append({
            'id': 1,
            'x': 1920,  # 在主显示器右边
            'y': 0,     # 顶部对齐
            'width': 1920,
            'height': 1080
        })
        
        logger.info("使用手动配置的显示器信息")
        return displays
    
    def _test_display_capture(self, display_index: int) -> bool:
        """测试指定显示器是否可以成功截图 - 跨平台支持"""
        try:
            if display_index >= len(self.displays):
                return False

            if IS_WINDOWS:
                # Windows 平台测试
                if MSS_AVAILABLE:
                    # 使用 mss 测试
                    try:
                        with mss.mss() as sct:
                            monitors = sct.monitors
                            if display_index + 1 < len(monitors):
                                tmp_fd, tmp_path = tempfile.mkstemp(suffix=".png")
                                os.close(tmp_fd)
                                try:
                                    sct.shot(monitor=display_index + 1, output=tmp_path)
                                    if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                                        logger.info(f"显示器 {display_index} 通过 mss 测试")
                                        os.remove(tmp_path)
                                        return True
                                finally:
                                    if os.path.exists(tmp_path):
                                        try:
                                            os.remove(tmp_path)
                                        except Exception:
                                            pass
                    except Exception as e:
                        logger.debug(f"mss 测试失败: {e}")
                
                # 回退到 pyautogui 测试
                display = self.displays[display_index]
                test_width = max(1, min(100, display['width']))
                test_height = max(1, min(100, display['height']))
                pyautogui.screenshot(region=(display['x'], display['y'], test_width, test_height))
                logger.info(f"显示器 {display_index} 通过 pyautogui 区域测试")
                return True
                
            elif IS_MACOS:
                # macOS 平台测试：优先使用 screencapture -D
                tmp_fd, tmp_path = tempfile.mkstemp(suffix=".png")
                os.close(tmp_fd)
                try:
                    cmd = ['screencapture', '-x', '-D', str(display_index + 1), tmp_path]
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
                    if result.returncode == 0 and os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                        logger.info(f"显示器 {display_index} 通过 screencapture -D 测试")
                        os.remove(tmp_path)
                        return True
                    else:
                        logger.debug(f"-D 测试失败: {result.stderr}")
                finally:
                    if os.path.exists(tmp_path):
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass

                # 回退到小区域测试
                display = self.displays[display_index]
                test_width = max(1, min(100, display['width']))
                test_height = max(1, min(100, display['height']))
                pyautogui.screenshot(region=(display['x'], display['y'], test_width, test_height))
                logger.info(f"显示器 {display_index} 通过 pyautogui 区域测试")
                return True
            else:
                # 其他平台，使用 pyautogui
                display = self.displays[display_index]
                test_width = max(1, min(100, display['width']))
                test_height = max(1, min(100, display['height']))
                pyautogui.screenshot(region=(display['x'], display['y'], test_width, test_height))
                logger.info(f"显示器 {display_index} 通过 pyautogui 区域测试")
                return True

        except Exception as e:
            logger.warning(f"显示器 {display_index} 测试截图失败: {e}")
            return False
    
    def capture_display(self, display_index: int = 0) -> Optional[str]:
        """截取指定显示器的屏幕 - 跨平台支持"""
        try:
            # 串行化截图，避免多线程冲突
            with capture_lock:
                if display_index >= len(self.displays):
                    logger.error(f"显示器索引 {display_index} 超出范围")
                    return None
                
                display = self.displays[display_index]
                logger.info(f"正在截取显示器 {display_index}: {display['width']}x{display['height']} at ({display['x']}, {display['y']})")
                
                # 检查区域是否有效
                if display['width'] <= 0 or display['height'] <= 0:
                    logger.error(f"显示器 {display_index} 尺寸无效: {display['width']}x{display['height']}")
                    return None
                
                # 根据平台选择截图方法
                if IS_WINDOWS:
                    # Windows 平台：优先使用 mss
                    if MSS_AVAILABLE:
                        filepath = self._capture_with_mss(display_index, display)
                        if filepath:
                            return filepath
                    
                    # 回退到 pyautogui
                    logger.info("mss 截图失败，回退到 pyautogui")
                    return self._capture_with_pyautogui(display_index, display)
                    
                elif IS_MACOS:
                    # macOS 平台：优先使用 screencapture
                    filepath = self._capture_with_screencapture(display_index, display)
                    if filepath:
                        return filepath
                    
                    # 回退到 pyautogui
                    logger.info("原生截图命令失败，回退到pyautogui")
                    return self._capture_with_pyautogui(display_index, display)
                else:
                    # 其他平台，使用 pyautogui
                    return self._capture_with_pyautogui(display_index, display)
            
        except Exception as e:
            logger.error(f"截图失败: {e}")
            return None
    
    def _capture_with_mss(self, display_index: int, display: dict) -> Optional[str]:
        """使用 mss 库截图（Windows 推荐方法）"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{display_index}_{timestamp}.png"
            filepath = os.path.join(os.getcwd(), filename)
            
            with mss.mss() as sct:
                monitors = sct.monitors
                # monitors[0] 是所有显示器的总区域，monitors[1:] 是各个显示器
                if display_index + 1 < len(monitors):
                    # 使用显示器编号直接截图
                    sct.shot(monitor=display_index + 1, output=filepath)
                    if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
                        logger.info(f"mss 截图成功: {filepath}")
                        return filepath
                    else:
                        logger.warning(f"mss 截图文件为空或不存在")
                
                # 如果直接截图失败，尝试区域截图
                monitor = {
                    'left': display['x'],
                    'top': display['y'],
                    'width': display['width'],
                    'height': display['height']
                }
                sct.shot(monitor=monitor, output=filepath)
                if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
                    logger.info(f"mss 区域截图成功: {filepath}")
                    return filepath
                else:
                    logger.error(f"mss 区域截图失败")
                    return None
                    
        except Exception as e:
            logger.error(f"mss 截图异常: {e}")
            return None
    
    def _capture_with_screencapture(self, display_index: int, display: dict) -> Optional[str]:
        """使用macOS原生screencapture命令截图。
        优先使用 -D <编号> 整屏截图（编号从1开始），失败再用 -R 区域。
        """
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{display_index}_{timestamp}.png"
            filepath = os.path.join(os.getcwd(), filename)

            # 方式一：按显示器编号整屏截图
            cmd_whole = ['screencapture', '-x', '-D', str(display_index + 1), filepath]
            logger.info(f"执行screencapture整屏命令: {' '.join(cmd_whole)}")
            result = subprocess.run(cmd_whole, capture_output=True, text=True, timeout=10)
            if result.returncode == 0 and os.path.exists(filepath) and os.path.getsize(filepath) > 0:
                logger.info(f"screencapture(-D) 截图成功: {filepath}")
                return filepath
            else:
                logger.warning(f"screencapture(-D) 失败: {result.stderr or 'no output'}，回退到 -R 区域模式")

            # 方式二：区域模式
            region = f"{display['x']},{display['y']},{display['width']},{display['height']}"
            cmd_region = ['screencapture', '-x', '-R', region, filepath]
            logger.info(f"执行screencapture区域命令: {' '.join(cmd_region)}")
            result = subprocess.run(cmd_region, capture_output=True, text=True, timeout=10)
            if result.returncode == 0 and os.path.exists(filepath) and os.path.getsize(filepath) > 0:
                logger.info(f"screencapture(-R) 截图成功: {filepath}")
                return filepath
            else:
                logger.error(f"screencapture(-R) 截图失败: {result.stderr or 'no output'}")
                return None

        except Exception as e:
            logger.error(f"screencapture截图异常: {e}")
            return None
    
    def _capture_with_pyautogui(self, display_index: int, display: dict) -> Optional[str]:
        """使用pyautogui截图（备用方案）"""
        try:
            # 使用pyautogui截取指定区域
            try:
                screenshot = pyautogui.screenshot(region=(
                    display['x'], 
                    display['y'], 
                    display['width'], 
                    display['height']
                ))
            except Exception as e:
                logger.error(f"pyautogui截图失败: {e}")
                # 如果指定区域失败，尝试截取整个屏幕然后裁剪
                if display_index == 0:
                    # 主显示器，直接截取整个屏幕
                    screenshot = pyautogui.screenshot()
                else:
                    # 其他显示器，尝试截取更大的区域
                    logger.info("尝试截取整个屏幕区域")
                    screenshot = pyautogui.screenshot()
                    
                    # 检查截图尺寸
                    logger.info(f"实际截图尺寸: {screenshot.size[0]}x{screenshot.size[1]}")
                    logger.info(f"需要截取区域: ({display['x']}, {display['y']}) 到 ({display['x'] + display['width']}, {display['y'] + display['height']})")
                    
                    # 如果截图成功但区域不对，返回None
                    if screenshot.size[0] < display['x'] + display['width']:
                        logger.error(f"屏幕宽度不足，无法截取显示器 {display_index}")
                        logger.error(f"需要宽度: {display['x'] + display['width']}, 实际宽度: {screenshot.size[0]}")
                        return None
                    
                    if screenshot.size[1] < display['y'] + display['height']:
                        logger.error(f"屏幕高度不足，无法截取显示器 {display_index}")
                        logger.error(f"需要高度: {display['y'] + display['height']}, 实际高度: {screenshot.size[1]}")
                        return None
                    
                    # 裁剪到指定区域
                    try:
                        screenshot = screenshot.crop((
                            display['x'], 
                            display['y'], 
                            display['x'] + display['width'], 
                            display['y'] + display['height']
                        ))
                        logger.info(f"成功裁剪到指定区域: {display['width']}x{display['height']}")
                    except Exception as crop_error:
                        logger.error(f"裁剪失败: {crop_error}")
                        return None
            
            # 保存截图
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{display_index}_{timestamp}.png"
            filepath = os.path.join(os.getcwd(), filename)
            
            screenshot.save(filepath)
            logger.info(f"pyautogui截图已保存: {filepath}")
            
            return filepath
            
        except Exception as e:
            logger.error(f"pyautogui截图失败: {e}")
            return None
    
    def capture_all_displays(self) -> list:
        """截取所有显示器"""
        screenshots = []
        for i in range(len(self.displays)):
            filepath = self.capture_display(i)
            if filepath:
                screenshots.append((i, filepath))
        return screenshots

# 创建截图管理器实例
screenshot_manager = ScreenshotManager()

def check_user_permission(user_id):
    """检查用户是否有权限使用机器人"""
    if user_id in ALLOWED_USERS:
        return True
    else:
        logger.warning(f"未授权用户尝试使用机器人: {user_id}")
        return False

def send_unauthorized_message(message):
    """发送未授权消息"""
    unauthorized_text = """
🚫 **访问被拒绝**

抱歉，您没有权限使用此机器人。

如需使用权限，请联系管理员。
    """
    safe_reply(message, unauthorized_text, parse_mode='Markdown')

def create_main_keyboard():
    """创建主菜单键盘 - 根据实际显示器数量动态生成按钮"""
    keyboard = InlineKeyboardMarkup()
    
    # 获取实际显示器数量
    display_count = len(screenshot_manager.displays)
    
    # 第一行到第N行：为每个显示器生成截图按钮
    # 每行最多放2个按钮
    display_buttons = []
    for i in range(display_count):
        if i == 0:
            button_text = "📸 截图主显示器"
        else:
            button_text = f"📸 截图显示器{i}"
        display_buttons.append(InlineKeyboardButton(button_text, callback_data=f"screenshot_{i}"))
    
    # 每行放2个按钮
    for i in range(0, len(display_buttons), 2):
        if i + 1 < len(display_buttons):
            keyboard.row(display_buttons[i], display_buttons[i + 1])
        else:
            keyboard.row(display_buttons[i])
    
    # 多显示器截图按钮
    keyboard.row(
        InlineKeyboardButton("📸 截图所有显示器", callback_data="screenshot_all")
    )
    
    # 信息和管理
    keyboard.row(
        InlineKeyboardButton("🖥️ 显示器信息", callback_data="displays"),
        InlineKeyboardButton("🔧 管理员", callback_data="admin_menu")
    )
    
    # 帮助
    keyboard.row(
        InlineKeyboardButton("❓ 帮助", callback_data="help")
    )
    
    return keyboard

def create_admin_keyboard():
    """创建管理员菜单键盘"""
    keyboard = InlineKeyboardMarkup()
    
    # 第一行：用户管理
    keyboard.row(
        InlineKeyboardButton("👥 查看用户", callback_data="admin_users"),
        InlineKeyboardButton("📊 状态", callback_data="admin_status")
    )
    
    # 第二行：返回主菜单
    keyboard.row(
        InlineKeyboardButton("🔙 返回主菜单", callback_data="main_menu")
    )
    
    return keyboard

def create_persistent_keyboard():
    """创建持久显示的主菜单键盘 - 根据实际显示器数量动态生成按钮"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=False)
    
    # 获取实际显示器数量
    display_count = len(screenshot_manager.displays)
    
    # 为每个显示器生成截图按钮
    # 每行最多放2个按钮
    display_buttons = []
    for i in range(display_count):
        if i == 0:
            button_text = "📸 截图主显示器"
        else:
            button_text = f"📸 截图显示器{i}"
        display_buttons.append(KeyboardButton(button_text))
    
    # 每行放2个按钮
    for i in range(0, len(display_buttons), 2):
        if i + 1 < len(display_buttons):
            keyboard.row(display_buttons[i], display_buttons[i + 1])
        else:
            keyboard.row(display_buttons[i])
    
    # 多显示器截图
    keyboard.row(
        KeyboardButton("📸 截图所有显示器")
    )
    
    # 信息和管理
    keyboard.row(
        KeyboardButton("🖥️ 显示器信息"),
        KeyboardButton("🔧 管理员")
    )
    
    # 帮助
    keyboard.row(
        KeyboardButton("❓ 帮助")
    )
    
    return keyboard

@bot.message_handler(commands=['admin'])
def admin_commands(message):
    """管理员命令"""
    # 检查用户权限
    if not check_user_permission(message.from_user.id):
        send_unauthorized_message(message)
        return
    
    # 解析命令参数
    command_parts = message.text.split()
    
    if len(command_parts) < 2:
        admin_help = """
🔧 **管理员命令**

• `/admin users` - 显示当前白名单用户
• `/admin add <user_id>` - 添加用户到白名单
• `/admin remove <user_id>` - 从白名单移除用户
• `/admin status` - 显示机器人状态
        """
        safe_reply(message, admin_help, parse_mode='Markdown')
        return
    
    subcommand = command_parts[1].lower()
    
    if subcommand == 'users':
        users_list = "👥 **当前白名单用户：**\n\n"
        for i, user_id in enumerate(ALLOWED_USERS, 1):
            users_list += f"{i}. `{user_id}`\n"
        safe_reply(message, users_list, parse_mode='Markdown')
        
    elif subcommand == 'status':
        status_text = f"""
🤖 **机器人状态**

• 白名单用户数量: {len(ALLOWED_USERS)}
• 检测到显示器数量: {len(screenshot_manager.displays)}
• 机器人运行状态: ✅ 正常
        """
        safe_reply(message, status_text, parse_mode='Markdown')
        
    elif subcommand == 'add' and len(command_parts) > 2:
        try:
            new_user_id = int(command_parts[2])
            if new_user_id not in ALLOWED_USERS:
                ALLOWED_USERS.append(new_user_id)
                safe_reply(message, f"✅ 用户 `{new_user_id}` 已添加到白名单", parse_mode='Markdown')
                logger.info(f"管理员 {message.from_user.id} 添加用户 {new_user_id} 到白名单")
            else:
                safe_reply(message, f"⚠️ 用户 `{new_user_id}` 已在白名单中", parse_mode='Markdown')
        except ValueError:
            safe_reply(message, "❌ 无效的用户ID，请使用数字", parse_mode='Markdown')
            
    elif subcommand == 'remove' and len(command_parts) > 2:
        try:
            user_id_to_remove = int(command_parts[2])
            if user_id_to_remove in ALLOWED_USERS:
                ALLOWED_USERS.remove(user_id_to_remove)
                safe_reply(message, f"✅ 用户 `{user_id_to_remove}` 已从白名单移除", parse_mode='Markdown')
                logger.info(f"管理员 {message.from_user.id} 从白名单移除用户 {user_id_to_remove}")
            else:
                safe_reply(message, f"⚠️ 用户 `{user_id_to_remove}` 不在白名单中", parse_mode='Markdown')
        except ValueError:
            safe_reply(message, "❌ 无效的用户ID，请使用数字", parse_mode='Markdown')
    else:
        safe_reply(message, "❌ 无效的管理员命令，发送 `/admin` 查看帮助", parse_mode='Markdown')

@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    """欢迎消息和帮助信息"""
    # 检查用户权限
    if not check_user_permission(message.from_user.id):
        send_unauthorized_message(message)
        return
    
    platform_name = "Windows" if IS_WINDOWS else "macOS" if IS_MACOS else platform.system()
    welcome_text = f"""
🖥️ **截图机器人** ({platform_name})

欢迎使用！我可以帮你截取屏幕截图。

**使用方式：**
• 点击下方按钮快速操作（按钮会一直显示）
• 或使用传统命令（如 `/screenshot`）

**可用命令：**
• `/screenshot` - 截取主显示器
• `/screenshot 1` - 截取第二个显示器  
• `/screenshot all` - 截取所有显示器
• `/displays` - 显示显示器信息
• `/admin` - 管理员命令

现在就开始使用吧！ 📸
    """
    
    keyboard = create_persistent_keyboard()
    safe_reply(message, welcome_text, parse_mode='Markdown', reply_markup=keyboard)

@bot.message_handler(commands=['displays'])
def show_displays(message):
    """显示所有显示器信息"""
    # 检查用户权限
    if not check_user_permission(message.from_user.id):
        send_unauthorized_message(message)
        return
    
    displays_info = "🖥️ **可用显示器：**\n\n"
    
    for i, display in enumerate(screenshot_manager.displays):
        displays_info += f"**显示器 {i}:**\n"
        displays_info += f"• 分辨率: {display['width']} x {display['height']}\n"
        displays_info += f"• 位置: ({display['x']}, {display['y']})\n"
        displays_info += f"• 使用命令: `/screenshot {i}`\n\n"
    
    try:
        safe_reply(message, displays_info, parse_mode='Markdown')
    except Exception as e:
        logger.error(f"显示器信息发送失败: {e}")

@bot.message_handler(commands=['screenshot', 'shot'])
def handle_screenshot_command(message):
    """处理截图命令"""
    # 检查用户权限
    if not check_user_permission(message.from_user.id):
        send_unauthorized_message(message)
        return
    
    try:
        # 解析命令参数
        command_parts = message.text.split()
        display_index = 0  # 默认主显示器
        
        if len(command_parts) > 1:
            arg = command_parts[1].lower()
            if arg == 'all':
                # 截取所有显示器
                safe_reply(message, "📸 正在截取所有显示器...")
                screenshots = screenshot_manager.capture_all_displays()
                
                if screenshots:
                    for display_idx, filepath in screenshots:
                        with open(filepath, 'rb') as photo:
                            bot.send_photo(
                                message.chat.id, 
                                photo, 
                                caption=f"🖥️ 显示器 {display_idx} 截图"
                            )
                        # 删除临时文件
                        os.remove(filepath)
                    safe_reply(message, "✅ 所有显示器截图完成！")
                else:
                    safe_reply(message, "❌ 截图失败，请检查系统权限")
                return
            else:
                try:
                    display_index = int(arg)
                except ValueError:
                    safe_reply(message, "❌ 无效的显示器索引，请使用数字")
                    return
        
        # 截取指定显示器
        safe_reply(message, f"📸 正在截取显示器 {display_index}...")
        filepath = screenshot_manager.capture_display(display_index)
        
        if filepath:
            with open(filepath, 'rb') as photo:
                safe_send_photo(
                    message.chat.id, 
                    photo, 
                    caption=f"🖥️ 显示器 {display_index} 截图\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                )
            # 删除临时文件
            os.remove(filepath)
            safe_reply(message, "✅ 截图完成！")
        else:
            safe_reply(message, "❌ 截图失败，请检查系统权限或显示器索引")
            
    except Exception as e:
        logger.error(f"处理截图命令时出错: {e}")
        safe_reply(message, f"❌ 发生错误: {str(e)}")

@bot.message_handler(func=lambda message: True)
def handle_text_messages(message):
    """处理文本消息"""
    # 检查用户权限
    if not check_user_permission(message.from_user.id):
        send_unauthorized_message(message)
        return
    
    text = message.text.strip()
    
    # 处理持久键盘按钮 - 动态支持所有显示器
    # 检查是否是"截图主显示器"按钮
    if text == "📸 截图主显示器":
        # 截取主显示器
        safe_reply(message, "📸 正在截取主显示器...")
        filepath = screenshot_manager.capture_display(0)
        
        if filepath:
            with open(filepath, 'rb') as photo:
                safe_send_photo(
                    message.chat.id, 
                    photo, 
                    caption=f"🖥️ 主显示器截图\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                )
            # 删除临时文件
            os.remove(filepath)
            safe_reply(message, "✅ 主显示器截图完成！")
        else:
            safe_reply(message, "❌ 截图失败，请检查系统权限")
            return
    
    # 检查是否是"截图显示器N"按钮（动态匹配所有显示器）
    elif text.startswith("📸 截图显示器"):
        # 提取显示器编号
        try:
            # 从文本中提取数字，例如"📸 截图显示器1" -> 1
            match = re.search(r'显示器(\d+)', text)
            if match:
                display_index = int(match.group(1))
                
                # 验证显示器索引是否有效
                if display_index < len(screenshot_manager.displays):
                    safe_reply(message, f"📸 正在截取显示器{display_index}...")
                    filepath = screenshot_manager.capture_display(display_index)
                    
                    if filepath:
                        with open(filepath, 'rb') as photo:
                            safe_send_photo(
                                message.chat.id, 
                                photo, 
                                caption=f"🖥️ 显示器{display_index}截图\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                            )
                        # 删除临时文件
                        os.remove(filepath)
                        safe_reply(message, f"✅ 显示器{display_index}截图完成！")
                    else:
                        safe_reply(message, "❌ 截图失败，请检查系统权限或显示器配置")
                else:
                    safe_reply(message, f"❌ 显示器{display_index}不存在，当前共有{len(screenshot_manager.displays)}个显示器")
            else:
                safe_reply(message, "❌ 无法识别显示器编号")
        except Exception as e:
            logger.error(f"处理显示器截图按钮时出错: {e}")
            safe_reply(message, f"❌ 发生错误: {str(e)}")
            return
            
    elif text == "📸 截图所有显示器":
        # 截取所有显示器
        try:
            safe_reply(message, "📸 正在截取所有显示器...")
            screenshots = screenshot_manager.capture_all_displays()
            
            if screenshots:
                for display_idx, filepath in screenshots:
                    with open(filepath, 'rb') as photo:
                        safe_send_photo(
                            message.chat.id, 
                            photo, 
                            caption=f"🖥️ 显示器 {display_idx} 截图"
                        )
                    # 删除临时文件
                    os.remove(filepath)
                safe_reply(message, "✅ 所有显示器截图完成！")
            else:
                safe_reply(message, "❌ 截图失败，请检查系统权限")
        except Exception as e:
            logger.error(f"处理所有截图时出错: {e}")
            safe_reply(message, f"❌ 发生错误: {str(e)}")
            
    elif text == "🖥️ 显示器信息":
        # 显示显示器信息
        displays_info = "🖥️ **可用显示器：**\n\n"
        
        for i, display in enumerate(screenshot_manager.displays):
            displays_info += f"**显示器 {i}:**\n"
            displays_info += f"• 分辨率: {display['width']} x {display['height']}\n"
            displays_info += f"• 位置: ({display['x']}, {display['y']})\n"
            displays_info += f"• 使用命令: `/screenshot {i}`\n\n"
        
        safe_reply(message, displays_info, parse_mode='Markdown')
        
    elif text == "🔧 管理员":
        # 显示管理员菜单
        admin_text = """
🔧 **管理员菜单**

选择要执行的管理操作：
        """
        keyboard = create_admin_keyboard()
        safe_reply(message, admin_text, parse_mode='Markdown', reply_markup=keyboard)
        
    elif text == "❓ 帮助":
        # 显示帮助信息
        help_text = """
❓ **帮助信息**

**按钮功能：**
• 📸 截图主显示器 - 截取左边显示器
• 📸 截图显示器1 - 截取第二个显示器
• 📸 截图所有显示器 - 截取所有显示器
• 🖥️ 显示器信息 - 显示显示器配置
• 🔧 管理员 - 管理白名单用户

**传统命令：**
• `/screenshot` - 截取主显示器
• `/screenshot 1` - 截取第二个显示器
• `/screenshot all` - 截取所有显示器
• `/displays` - 显示显示器信息
• `/admin` - 管理员命令
        """
        safe_reply(message, help_text, parse_mode='Markdown')
        
    # 处理传统快捷方式
    elif text.lower() in ['截图', 'shot', 'screenshot']:
        # 快速截图
        handle_screenshot_command(message)
    elif text.lower() in ['所有', 'all', '全部']:
        # 截取所有显示器
        try:
            safe_reply(message, "📸 正在截取所有显示器...")
            screenshots = screenshot_manager.capture_all_displays()
            
            if screenshots:
                for display_idx, filepath in screenshots:
                    with open(filepath, 'rb') as photo:
                        safe_send_photo(
                            message.chat.id, 
                            photo, 
                            caption=f"🖥️ 显示器 {display_idx} 截图"
                        )
                    # 删除临时文件
                    os.remove(filepath)
                safe_reply(message, "✅ 所有显示器截图完成！")
            else:
                safe_reply(message, "❌ 截图失败，请检查系统权限")
        except Exception as e:
            logger.error(f"处理所有截图时出错: {e}")
            safe_reply(message, f"❌ 发生错误: {str(e)}")
    else:
        # 其他消息，显示帮助
        keyboard = create_persistent_keyboard()
        safe_reply(message, "🤔 我不太明白，请点击下方按钮或发送 `/help` 查看可用命令", reply_markup=keyboard)

@bot.callback_query_handler(func=lambda call: True)
def handle_callback_query(call):
    """处理按钮回调查询"""
    # 检查用户权限
    if not check_user_permission(call.from_user.id):
        bot.answer_callback_query(call.id, "❌ 您没有权限使用此机器人", show_alert=True)
        return
    
    try:
        data = call.data
        
        if data == "main_menu":
            # 返回主菜单
            platform_name = "Windows" if IS_WINDOWS else "macOS" if IS_MACOS else platform.system()
            welcome_text = f"""
🖥️ **截图机器人** ({platform_name})

欢迎使用！我可以帮你截取屏幕截图。

**使用方式：**
• 点击下方按钮快速操作
• 或使用传统命令（如 `/screenshot`）

现在就开始使用吧！ 📸
            """
            keyboard = create_main_keyboard()
            safe_edit_message_text(
                welcome_text, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data == "help":
            # 显示帮助信息
            help_text = """
❓ **帮助信息**

**按钮功能：**
• 📸 截图主显示器 - 截取左边显示器
• 📸 截图显示器1 - 截取第二个显示器
• 📸 截图所有显示器 - 截取所有显示器
• 🖥️ 显示器信息 - 显示显示器配置
• 🔧 管理员 - 管理白名单用户

**传统命令：**
• `/screenshot` - 截取主显示器
• `/screenshot 1` - 截取第二个显示器
• `/screenshot all` - 截取所有显示器
• `/displays` - 显示显示器信息
• `/admin` - 管理员命令
            """
            keyboard = InlineKeyboardMarkup()
            keyboard.row(InlineKeyboardButton("🔙 返回主菜单", callback_data="main_menu"))
            safe_edit_message_text(
                help_text, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data == "displays":
            # 显示显示器信息
            displays_info = "🖥️ **可用显示器：**\n\n"
            
            for i, display in enumerate(screenshot_manager.displays):
                displays_info += f"**显示器 {i}:**\n"
                displays_info += f"• 分辨率: {display['width']} x {display['height']}\n"
                displays_info += f"• 位置: ({display['x']}, {display['y']})\n"
                displays_info += f"• 使用命令: `/screenshot {i}`\n\n"
            
            keyboard = InlineKeyboardMarkup()
            keyboard.row(InlineKeyboardButton("🔙 返回主菜单", callback_data="main_menu"))
            safe_edit_message_text(
                displays_info, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data == "admin_menu":
            # 显示管理员菜单
            admin_text = """
🔧 **管理员菜单**

选择要执行的管理操作：
            """
            keyboard = create_admin_keyboard()
            safe_edit_message_text(
                admin_text, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data == "admin_users":
            # 显示白名单用户
            users_list = "👥 **当前白名单用户：**\n\n"
            for i, user_id in enumerate(ALLOWED_USERS, 1):
                users_list += f"{i}. `{user_id}`\n"
            
            keyboard = InlineKeyboardMarkup()
            keyboard.row(InlineKeyboardButton("🔙 返回管理员菜单", callback_data="admin_menu"))
            safe_edit_message_text(
                users_list, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data == "admin_status":
            # 显示机器人状态
            status_text = f"""
🤖 **机器人状态**

• 白名单用户数量: {len(ALLOWED_USERS)}
• 检测到显示器数量: {len(screenshot_manager.displays)}
• 机器人运行状态: ✅ 正常
• 当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
            """
            keyboard = InlineKeyboardMarkup()
            keyboard.row(InlineKeyboardButton("🔙 返回管理员菜单", callback_data="admin_menu"))
            safe_edit_message_text(
                status_text, 
                call.message.chat.id, 
                call.message.message_id, 
                parse_mode='Markdown', 
                reply_markup=keyboard
            )
            
        elif data.startswith("screenshot_"):
            # 处理截图请求
            if data == "screenshot_all":
                # 截取所有显示器
                bot.answer_callback_query(call.id, "📸 正在截取所有显示器...")
                screenshots = screenshot_manager.capture_all_displays()
                
                if screenshots:
                    for display_idx, filepath in screenshots:
                        with open(filepath, 'rb') as photo:
                            bot.send_photo(
                                call.message.chat.id, 
                                photo, 
                                caption=f"🖥️ 显示器 {display_idx} 截图"
                            )
                        # 删除临时文件
                        os.remove(filepath)
                    
                    # 更新消息
                    keyboard = InlineKeyboardMarkup()
                    keyboard.row(InlineKeyboardButton("🔙 返回主菜单", callback_data="main_menu"))
                    safe_edit_message_text(
                        "✅ 所有显示器截图完成！", 
                        call.message.chat.id, 
                        call.message.message_id, 
                        reply_markup=keyboard
                    )
                else:
                    bot.answer_callback_query(call.id, "❌ 截图失败，请检查系统权限", show_alert=True)
            else:
                # 截取指定显示器
                display_index = int(data.split("_")[1])
                bot.answer_callback_query(call.id, f"📸 正在截取显示器 {display_index}...")
                
                filepath = screenshot_manager.capture_display(display_index)
                
                if filepath:
                    with open(filepath, 'rb') as photo:
                        bot.send_photo(
                            call.message.chat.id, 
                            photo, 
                            caption=f"🖥️ 显示器 {display_index} 截图\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                        )
                    # 删除临时文件
                    os.remove(filepath)
                    
                    # 更新消息
                    keyboard = InlineKeyboardMarkup()
                    keyboard.row(InlineKeyboardButton("🔙 返回主菜单", callback_data="main_menu"))
                    safe_edit_message_text(
                        f"✅ 显示器 {display_index} 截图完成！", 
                        call.message.chat.id, 
                        call.message.message_id, 
                        reply_markup=keyboard
                    )
                else:
                    bot.answer_callback_query(call.id, "❌ 截图失败，请检查系统权限", show_alert=True)
        
        # 确认回调查询已处理
        bot.answer_callback_query(call.id)
        
    except Exception as e:
        logger.error(f"处理回调查询时出错: {e}")
        bot.answer_callback_query(call.id, f"❌ 发生错误: {str(e)}", show_alert=True)

def main():
    """主函数"""
    logger.info("启动Telegram截图机器人...")
    
    try:
        # 检查权限
        logger.info("检查屏幕录制权限...")
        
        # 启动机器人
        logger.info("机器人已启动，等待消息...")
        bot.infinity_polling(timeout=10, long_polling_timeout=5)
        
    except KeyboardInterrupt:
        logger.info("收到中断信号，正在关闭机器人...")
    except Exception as e:
        logger.error(f"机器人运行出错: {e}")
    finally:
        logger.info("机器人已关闭")

if __name__ == "__main__":
    main()

