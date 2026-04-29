"""
文件批量处理工具
包含文件分类、归档、重命名、删除空文件等功能

版本: 2.0.0
新增功能:
- 幂等控制（避免重复处理）
- 重试机制（提升稳定性）
- 交互式确认模式
- 信号优雅处理
- 隐藏敏感异常堆栈
"""

__version__ = "2.0.0"
__author__ = "File Processor Team"

# 导出核心模块
from .exceptions import (
    FileProcessorError,
    ConfigurationError,
    DirectoryNotFoundError,
    FileOperationError,
    InvalidArgumentError,
    PermissionError,
    OperationAbortedError,
    IdempotentCheckError,
    RetryExhaustedError
)

from .config import ConfigManager
from .logger import Logger
from .idempotent import IdempotentManager, FileState
from .retry import RetryStrategy, RetryExecutor, with_retry, safe_file_operation
from .processor import FileProcessor, ProgressTracker, SignalHandler
from .cli import CLI

__all__ = [
    # 版本信息
    '__version__',
    
    # 异常类
    'FileProcessorError',
    'ConfigurationError',
    'DirectoryNotFoundError',
    'FileOperationError',
    'InvalidArgumentError',
    'PermissionError',
    'OperationAbortedError',
    'IdempotentCheckError',
    'RetryExhaustedError',
    
    # 核心类
    'ConfigManager',
    'Logger',
    'IdempotentManager',
    'FileState',
    'RetryStrategy',
    'RetryExecutor',
    'with_retry',
    'safe_file_operation',
    'FileProcessor',
    'ProgressTracker',
    'SignalHandler',
    'CLI'
]
