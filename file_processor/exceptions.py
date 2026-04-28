"""
异常处理模块
定义自定义异常类
"""

class FileProcessorError(Exception):
    """文件处理工具基础异常类"""
    pass


class ConfigurationError(FileProcessorError):
    """配置错误异常"""
    pass


class DirectoryNotFoundError(FileProcessorError):
    """目录不存在异常"""
    pass


class FileOperationError(FileProcessorError):
    """文件操作错误异常"""
    pass


class InvalidArgumentError(FileProcessorError):
    """参数无效异常"""
    pass


class PermissionError(FileProcessorError):
    """权限不足异常"""
    pass
