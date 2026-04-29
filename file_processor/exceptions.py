"""
异常处理模块
定义自定义异常类和用户友好的错误信息
"""


class FileProcessorError(Exception):
    """文件处理工具基础异常类"""
    
    def __init__(self, message: str, suggestion: str = None, error_code: int = 1):
        """
        初始化异常
        
        Args:
            message: 错误信息
            suggestion: 解决建议
            error_code: 错误代码
        """
        self.message = message
        self.suggestion = suggestion
        self.error_code = error_code
        super().__init__(self.message)
    
    def __str__(self):
        """返回用户友好的错误信息"""
        result = self.message
        if self.suggestion:
            result += f"\n💡 提示: {self.suggestion}"
        return result


class ConfigurationError(FileProcessorError):
    """配置错误异常"""
    
    def __init__(self, message: str, suggestion: str = None):
        super().__init__(
            message=message,
            suggestion=suggestion or "请检查配置文件格式是否正确，参考config.ini示例",
            error_code=6
        )


class DirectoryNotFoundError(FileProcessorError):
    """目录不存在异常"""
    
    def __init__(self, path: str, suggestion: str = None):
        super().__init__(
            message=f"目录不存在: {path}",
            suggestion=suggestion or "请检查目录路径是否正确，确保目录存在且有访问权限",
            error_code=3
        )


class FileOperationError(FileProcessorError):
    """文件操作错误异常"""
    
    def __init__(self, operation: str, path: str, detail: str = None, suggestion: str = None):
        message = f"文件操作失败: {operation} - {path}"
        if detail:
            message += f"\n详细信息: {detail}"
        super().__init__(
            message=message,
            suggestion=suggestion or "请检查文件是否被其他程序占用，或磁盘空间是否充足",
            error_code=5
        )


class InvalidArgumentError(FileProcessorError):
    """参数无效异常"""
    
    def __init__(self, message: str, suggestion: str = None):
        super().__init__(
            message=message,
            suggestion=suggestion or "使用 --help 参数查看帮助信息",
            error_code=2
        )


class PermissionError(FileProcessorError):
    """权限不足异常"""
    
    def __init__(self, path: str, operation: str = "访问", suggestion: str = None):
        super().__init__(
            message=f"权限不足: 无法{operation} {path}",
            suggestion=suggestion or "请检查文件/目录权限，或尝试使用管理员权限运行",
            error_code=4
        )


class OperationAbortedError(FileProcessorError):
    """操作被中止异常"""
    
    def __init__(self, reason: str = "用户取消"):
        super().__init__(
            message=f"操作已中止: {reason}",
            suggestion="如需继续，请重新运行命令",
            error_code=10
        )


class IdempotentCheckError(FileProcessorError):
    """幂等检查错误异常"""
    
    def __init__(self, message: str, suggestion: str = None):
        super().__init__(
            message=message,
            suggestion=suggestion or "幂等控制文件可能已损坏，如需强制运行请使用 --force 参数",
            error_code=8
        )


class RetryExhaustedError(FileProcessorError):
    """重试耗尽异常"""
    
    def __init__(self, operation: str, retries: int, last_error: str = None):
        message = f"操作重试次数已耗尽: {operation} (共尝试 {retries} 次)"
        if last_error:
            message += f"\n最后一次错误: {last_error}"
        super().__init__(
            message=message,
            suggestion="请检查网络连接、文件状态或系统资源后重试",
            error_code=9
        )
