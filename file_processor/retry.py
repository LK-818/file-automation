"""
重试机制模块
提供可配置的重试功能，提升文件操作的稳定性
"""

import time
import random
from typing import Callable, TypeVar, Tuple, Any, List, Optional
from functools import wraps

from .logger import Logger
from .exceptions import RetryExhaustedError


T = TypeVar('T')


class RetryStrategy:
    """重试策略基类"""
    
    def __init__(self, max_retries: int = 3, initial_delay: float = 1.0,
                 backoff_factor: float = 2.0, jitter: bool = True):
        """
        初始化重试策略
        
        Args:
            max_retries: 最大重试次数
            initial_delay: 初始延迟时间（秒）
            backoff_factor: 退避因子（每次重试延迟的倍数）
            jitter: 是否添加随机抖动
        """
        self.max_retries = max_retries
        self.initial_delay = initial_delay
        self.backoff_factor = backoff_factor
        self.jitter = jitter
    
    def get_delay(self, attempt: int) -> float:
        """
        获取第N次重试的延迟时间
        
        Args:
            attempt: 当前尝试次数（从0开始）
            
        Returns:
            延迟时间（秒）
        """
        if attempt <= 0:
            return 0.0
        
        # 指数退避
        delay = self.initial_delay * (self.backoff_factor ** (attempt - 1))
        
        # 添加随机抖动（避免多个操作同时重试）
        if self.jitter:
            delay = delay * (0.5 + random.random())
        
        return delay


class RetryExecutor:
    """重试执行器"""
    
    def __init__(self, strategy: RetryStrategy = None, logger: Logger = None,
                 retry_exceptions: Tuple[type, ...] = None):
        """
        初始化重试执行器
        
        Args:
            strategy: 重试策略
            logger: 日志记录器
            retry_exceptions: 需要重试的异常类型元组
        """
        self.strategy = strategy or RetryStrategy()
        self.logger = logger
        self.retry_exceptions = retry_exceptions or (
            OSError,
            IOError,
            TimeoutError,
            ConnectionError
        )
    
    def execute(self, func: Callable[..., T], *args, **kwargs) -> T:
        """
        执行函数（带重试）
        
        Args:
            func: 要执行的函数
            *args: 位置参数
            **kwargs: 关键字参数
            
        Returns:
            函数执行结果
            
        Raises:
            RetryExhaustedError: 重试次数耗尽
            Exception: 其他异常（不在重试列表中的异常）
        """
        last_error = None
        
        for attempt in range(self.strategy.max_retries + 1):
            try:
                result = func(*args, **kwargs)
                
                if attempt > 0 and self.logger:
                    self.logger.info(
                        f"操作成功（第 {attempt + 1} 次尝试）: {func.__name__}"
                    )
                
                return result
                
            except self.retry_exceptions as e:
                last_error = e
                
                if attempt >= self.strategy.max_retries:
                    # 重试次数已耗尽
                    if self.logger:
                        self.logger.error(
                            f"操作重试次数已耗尽: {func.__name__} "
                            f"(共尝试 {self.strategy.max_retries + 1} 次)"
                        )
                    
                    raise RetryExhaustedError(
                        operation=func.__name__,
                        retries=self.strategy.max_retries + 1,
                        last_error=str(last_error)
                    )
                
                # 计算延迟
                delay = self.strategy.get_delay(attempt + 1)
                
                if self.logger:
                    self.logger.warning(
                        f"操作失败，将在 {delay:.2f} 秒后重试 "
                        f"(第 {attempt + 1} 次/{self.strategy.max_retries} 次): "
                        f"{func.__name__}。错误: {str(e)}"
                    )
                
                # 等待
                time.sleep(delay)
            
            except Exception as e:
                # 非重试异常，直接抛出
                if self.logger:
                    self.logger.error(
                        f"操作发生不可重试的错误: {func.__name__}。错误: {str(e)}"
                    )
                raise
        
        # 理论上不会执行到这里
        raise RetryExhaustedError(
            operation=func.__name__,
            retries=self.strategy.max_retries + 1,
            last_error=str(last_error) if last_error else "未知错误"
        )


def with_retry(max_retries: int = 3, initial_delay: float = 1.0,
               backoff_factor: float = 2.0, jitter: bool = True,
               retry_exceptions: Tuple[type, ...] = None,
               logger: Logger = None):
    """
    重试装饰器
    
    Args:
        max_retries: 最大重试次数
        initial_delay: 初始延迟时间（秒）
        backoff_factor: 退避因子
        jitter: 是否添加随机抖动
        retry_exceptions: 需要重试的异常类型元组
        logger: 日志记录器
        
    Returns:
        装饰器函数
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            strategy = RetryStrategy(
                max_retries=max_retries,
                initial_delay=initial_delay,
                backoff_factor=backoff_factor,
                jitter=jitter
            )
            
            executor = RetryExecutor(
                strategy=strategy,
                logger=logger,
                retry_exceptions=retry_exceptions
            )
            
            return executor.execute(func, *args, **kwargs)
        
        return wrapper
    
    return decorator


# 便捷函数
def safe_file_operation(operation: Callable[..., T], *args,
                        max_retries: int = 3, logger: Logger = None, **kwargs) -> T:
    """
    安全执行文件操作（带重试）
    
    Args:
        operation: 要执行的操作函数
        *args: 位置参数
        max_retries: 最大重试次数
        logger: 日志记录器
        **kwargs: 关键字参数
        
    Returns:
        操作结果
    """
    strategy = RetryStrategy(max_retries=max_retries)
    executor = RetryExecutor(strategy=strategy, logger=logger)
    return executor.execute(operation, *args, **kwargs)
