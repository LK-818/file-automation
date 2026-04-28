"""
日志记录模块
提供统一的日志记录接口，支持控制台和文件输出
"""

import logging
import os
from typing import Optional
from datetime import datetime

from .exceptions import FileProcessorError


class Logger:
    """日志记录器类"""
    
    _instance = None
    
    def __new__(cls, *args, **kwargs):
        """单例模式，确保全局只有一个日志实例"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self, log_level: str = "INFO", log_file: Optional[str] = None, 
                 dry_run: bool = False):
        """
        初始化日志记录器
        
        Args:
            log_level: 日志级别 (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            log_file: 日志文件路径，如果为None则只输出到控制台
            dry_run: 是否为试运行模式，如果是则日志中会标记出来
        """
        if self._initialized:
            return
        
        self.dry_run = dry_run
        self._initialized = True
        self._setup_logger(log_level, log_file)
    
    def _setup_logger(self, log_level: str, log_file: Optional[str]):
        """
        设置日志记录器
        
        Args:
            log_level: 日志级别
            log_file: 日志文件路径
        """
        # 转换日志级别字符串为logging常量
        level_map = {
            'DEBUG': logging.DEBUG,
            'INFO': logging.INFO,
            'WARNING': logging.WARNING,
            'ERROR': logging.ERROR,
            'CRITICAL': logging.CRITICAL
        }
        level = level_map.get(log_level.upper(), logging.INFO)
        
        # 创建日志记录器
        self.logger = logging.getLogger('file_processor')
        self.logger.setLevel(level)
        self.logger.handlers.clear()  # 清除已有处理器
        
        # 创建格式器
        dry_run_prefix = "[试运行] " if self.dry_run else ""
        formatter = logging.Formatter(
            f'{dry_run_prefix}%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # 控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        # 文件处理器（如果指定了日志文件）
        if log_file:
            try:
                # 确保日志目录存在
                log_dir = os.path.dirname(log_file)
                if log_dir and not os.path.exists(log_dir):
                    os.makedirs(log_dir, exist_ok=True)
                
                file_handler = logging.FileHandler(log_file, encoding='utf-8')
                file_handler.setLevel(level)
                file_handler.setFormatter(formatter)
                self.logger.addHandler(file_handler)
            except Exception as e:
                # 如果文件处理器创建失败，只输出到控制台
                self.logger.warning(f"无法创建日志文件: {str(e)}，日志将只输出到控制台")
    
    def debug(self, message: str):
        """记录调试级别日志"""
        self.logger.debug(message)
    
    def info(self, message: str):
        """记录信息级别日志"""
        self.logger.info(message)
    
    def warning(self, message: str):
        """记录警告级别日志"""
        self.logger.warning(message)
    
    def error(self, message: str):
        """记录错误级别日志"""
        self.logger.error(message)
    
    def critical(self, message: str):
        """记录严重错误级别日志"""
        self.logger.critical(message)
    
    def log_operation(self, operation: str, source: str, target: str = None, success: bool = True):
        """
        记录文件操作日志
        
        Args:
            operation: 操作类型（移动、复制、重命名、删除等）
            source: 源文件路径
            target: 目标文件路径（可选）
            success: 操作是否成功
        """
        status = "成功" if success else "失败"
        if target:
            message = f"{operation}: {source} -> {target} [{status}]"
        else:
            message = f"{operation}: {source} [{status}]"
        
        if success:
            self.info(message)
        else:
            self.error(message)
    
    def log_statistics(self, stats: dict):
        """
        记录统计信息
        
        Args:
            stats: 统计信息字典
        """
        self.info("=" * 60)
        self.info("操作统计:")
        for key, value in stats.items():
            self.info(f"  {key}: {value}")
        self.info("=" * 60)
