"""
核心文件处理模块
实现文件分类、归档、重命名、删除空文件等核心功能
"""

import os
import shutil
import re
import sys
import signal
from typing import Dict, List, Tuple, Optional, Callable
from datetime import datetime
from contextlib import contextmanager

from .logger import Logger
from .idempotent import IdempotentManager, FileState
from .retry import RetryStrategy, RetryExecutor, safe_file_operation
from .exceptions import (
    DirectoryNotFoundError, FileOperationError, 
    InvalidArgumentError, PermissionError,
    OperationAbortedError
)


class ProgressTracker:
    """进度追踪器"""
    
    def __init__(self, total: int, logger: Logger, show_progress: bool = True,
                 description: str = "处理中"):
        """
        初始化进度追踪器
        
        Args:
            total: 总项目数
            logger: 日志记录器
            show_progress: 是否显示进度
            description: 进度描述
        """
        self.total = max(total, 0)
        self.current = 0
        self.logger = logger
        self.show_progress = show_progress
        self.description = description
        self.start_time = datetime.now()
        self._last_printed_line = ""
    
    def update(self, increment: int = 1):
        """
        更新进度
        
        Args:
            increment: 增量值
        """
        self.current += increment
        if self.show_progress and self.total > 0:
            self._print_progress()
    
    def _clear_line(self):
        """清除当前行"""
        if sys.stdout.isatty():
            # 在终端中，使用回车和空格清除
            sys.stdout.write('\r' + ' ' * len(self._last_printed_line) + '\r')
            sys.stdout.flush()
    
    def _print_progress(self):
        """打印进度条"""
        if self.total <= 0:
            return
        
        percent = (self.current / self.total) * 100
        bar_length = 40
        filled_length = int(bar_length * self.current // self.total)
        bar = '█' * filled_length + '-' * (bar_length - filled_length)
        
        # 计算预估剩余时间
        elapsed = (datetime.now() - self.start_time).total_seconds()
        eta_str = ""
        if self.current > 0 and elapsed > 0:
            rate = self.current / elapsed
            remaining = (self.total - self.current) / rate
            if remaining > 3600:
                eta_str = f" 剩余: {int(remaining/3600)}小时{int((remaining%3600)/60)}分"
            elif remaining > 60:
                eta_str = f" 剩余: {int(remaining/60)}分{int(remaining%60)}秒"
            else:
                eta_str = f" 剩余: {int(remaining)}秒"
        
        # 构建进度行
        progress_line = f"\r{self.description}: |{bar}| {percent:5.1f}% ({self.current}/{self.total}){eta_str}"
        
        # 打印进度
        if sys.stdout.isatty():
            sys.stdout.write(progress_line)
            sys.stdout.flush()
            self._last_printed_line = progress_line
        else:
            # 非终端环境，只在整数百分比时打印
            if int(percent) > int((self.current - 1) / self.total * 100):
                self.logger.info(f"{self.description}: {percent:.1f}% ({self.current}/{self.total})")
    
    def finish(self, message: str = None):
        """
        完成进度追踪
        
        Args:
            message: 完成消息
        """
        if self.show_progress and self.total > 0:
            # 确保显示100%
            self.current = self.total
            self._print_progress()
            
            # 换行
            if sys.stdout.isatty():
                sys.stdout.write('\n')
                sys.stdout.flush()
        
        if message:
            self.logger.info(message)


class SignalHandler:
    """信号处理器（用于优雅处理中断）"""
    
    def __init__(self, logger: Logger):
        """
        初始化信号处理器
        
        Args:
            logger: 日志记录器
        """
        self.logger = logger
        self.interrupted = False
        self._original_handlers = {}
    
    def __enter__(self):
        """进入上下文"""
        # 注册信号处理
        self._register_handlers()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文"""
        self._restore_handlers()
        
        if self.interrupted:
            raise OperationAbortedError("用户中断操作")
        
        return False
    
    def _register_handlers(self):
        """注册信号处理器"""
        signals_to_handle = [
            signal.SIGINT,   # Ctrl+C
            signal.SIGTERM,  # 终止信号
        ]
        
        # Windows 不支持 SIGQUIT
        if hasattr(signal, 'SIGQUIT'):
            signals_to_handle.append(signal.SIGQUIT)
        
        for sig in signals_to_handle:
            try:
                original_handler = signal.signal(sig, self._handle_signal)
                self._original_handlers[sig] = original_handler
            except Exception:
                # 某些信号可能无法注册，忽略
                pass
    
    def _restore_handlers(self):
        """恢复原始信号处理器"""
        for sig, handler in self._original_handlers.items():
            try:
                signal.signal(sig, handler)
            except Exception:
                pass
    
    def _handle_signal(self, signum, frame):
        """处理信号"""
        self.interrupted = True
        self.logger.warning("\n⚠️ 收到中断信号，正在停止操作...")
        self.logger.info("💡 提示: 已处理的文件状态已保存，下次运行将跳过已处理的文件")


class FileProcessor:
    """文件处理器类，实现所有核心文件操作功能"""
    
    def __init__(self, logger: Logger, dry_run: bool = False, 
                 show_progress: bool = True,
                 idempotent_manager: IdempotentManager = None,
                 retry_strategy: RetryStrategy = None):
        """
        初始化文件处理器
        
        Args:
            logger: 日志记录器实例
            dry_run: 是否为试运行模式，只记录日志不执行实际操作
            show_progress: 是否显示执行进度
            idempotent_manager: 幂等管理器
            retry_strategy: 重试策略
        """
        self.logger = logger
        self.dry_run = dry_run
        self.show_progress = show_progress
        self.idempotent_manager = idempotent_manager
        self.retry_strategy = retry_strategy or RetryStrategy(max_retries=3)
        self.retry_executor = RetryExecutor(
            strategy=self.retry_strategy,
            logger=logger
        )
        
        self.stats = {
            'processed': 0,
            'success': 0,
            'failed': 0,
            'skipped': 0,
            'idempotent_skipped': 0
        }
    
    def _reset_stats(self):
        """重置统计信息"""
        self.stats = {
            'processed': 0,
            'success': 0,
            'failed': 0,
            'skipped': 0,
            'idempotent_skipped': 0
        }
    
    def _ensure_directory_exists(self, directory: str):
        """
        确保目录存在，如果不存在则创建
        
        Args:
            directory: 目录路径
            
        Raises:
            PermissionError: 没有权限创建目录
            FileOperationError: 创建目录失败
        """
        if not os.path.exists(directory):
            try:
                if not self.dry_run:
                    os.makedirs(directory, exist_ok=True)
                self.logger.info(f"创建目录: {directory}")
            except PermissionError as e:
                raise PermissionError(
                    path=directory,
                    operation="创建"
                )
            except Exception as e:
                raise FileOperationError(
                    operation="创建目录",
                    path=directory,
                    detail=str(e)
                )
    
    def _is_subdirectory(self, parent: str, child: str) -> bool:
        """
        检查child目录是否是parent目录的子目录
        
        Args:
            parent: 父目录路径
            child: 子目录路径
            
        Returns:
            是否为子目录
        """
        # 规范化路径
        parent = os.path.normpath(os.path.abspath(parent))
        child = os.path.normpath(os.path.abspath(child))
        
        # 使用commonpath判断
        try:
            common = os.path.commonpath([parent, child])
            return common == parent and child != parent
        except ValueError:
            # 不同驱动器（Windows）
            return False
    
    def _get_unique_filename(self, filepath: str) -> str:
        """
        生成唯一的文件名（避免覆盖）
        
        Args:
            filepath: 原始文件路径
            
        Returns:
            唯一的文件路径
        """
        if not os.path.exists(filepath):
            return filepath
        
        base, ext = os.path.splitext(filepath)
        counter = 1
        while True:
            new_filepath = f"{base}_{counter}{ext}"
            if not os.path.exists(new_filepath):
                return new_filepath
            counter += 1
    
    def _check_idempotent(self, filepath: str, operation: str) -> bool:
        """
        检查幂等控制（文件是否已处理）
        
        Args:
            filepath: 文件路径
            operation: 操作类型
            
        Returns:
            是否应该跳过（已处理过）
        """
        if self.idempotent_manager is None:
            return False
        
        if self.idempotent_manager.is_processed(filepath, operation):
            self.stats['idempotent_skipped'] += 1
            self.logger.debug(f"幂等控制: 跳过已处理的文件: {filepath}")
            return True
        
        return False
    
    def _mark_processed(self, filepath: str, operation: str):
        """
        标记文件为已处理
        
        Args:
            filepath: 文件路径
            operation: 操作类型
        """
        if self.idempotent_manager is not None:
            self.idempotent_manager.mark_processed(filepath, operation)
    
    def _move_file(self, source: str, target: str, 
                   overwrite: bool = False,
                   operation: str = "移动") -> Tuple[bool, str]:
        """
        移动文件（内部方法，带重试）
        
        Args:
            source: 源文件路径
            target: 目标文件路径
            overwrite: 是否覆盖已存在的文件
            operation: 操作类型描述
            
        Returns:
            (操作是否成功, 实际目标路径)
        """
        actual_target = target
        
        try:
            if self.dry_run:
                self.logger.log_operation(f"{operation}（试运行）", source, target, True)
                return (True, target)
            
            # 确保目标目录存在
            target_dir = os.path.dirname(target)
            self._ensure_directory_exists(target_dir)
            
            # 处理文件名冲突
            if os.path.exists(target):
                if overwrite:
                    self.logger.warning(f"覆盖已存在的文件: {target}")
                else:
                    actual_target = self._get_unique_filename(target)
                    self.logger.warning(f"目标文件已存在，重命名为: {actual_target}")
            
            # 定义带重试的移动操作
            def do_move():
                shutil.move(source, actual_target)
                return True
            
            # 执行移动（带重试）
            success = self.retry_executor.execute(do_move)
            
            if success:
                self.logger.log_operation(operation, source, actual_target, True)
            return (success, actual_target)
            
        except PermissionError as e:
            self.logger.log_operation(operation, source, actual_target, False)
            self.logger.error(f"{operation}文件失败: 权限不足。请检查文件权限: {source}")
            return (False, actual_target)
        except FileNotFoundError as e:
            self.logger.log_operation(operation, source, actual_target, False)
            self.logger.error(f"{operation}文件失败: 源文件不存在或已被移动: {source}")
            return (False, actual_target)
        except Exception as e:
            self.logger.log_operation(operation, source, actual_target, False)
            self.logger.error(f"{operation}文件失败: {str(e)}")
            return (False, actual_target)
    
    def _count_files(self, source_dir: str, recursive: bool = True, 
                     skip_dirs: List[str] = None) -> int:
        """
        统计目录中的文件数量
        
        Args:
            source_dir: 源目录路径
            recursive: 是否递归统计
            skip_dirs: 要跳过的目录列表
            
        Returns:
            文件数量
        """
        count = 0
        skip_dirs = skip_dirs or []
        
        for root, dirs, files in os.walk(source_dir):
            # 检查是否需要跳过当前目录
            should_skip = False
            for skip_dir in skip_dirs:
                if self._is_subdirectory(skip_dir, root) or root == skip_dir:
                    should_skip = True
                    break
            
            if should_skip:
                continue
            
            count += len(files)
            
            if not recursive:
                break
        
        return count
    
    def _get_confirmation(self, message: str, default: bool = False) -> bool:
        """
        获取用户确认
        
        Args:
            message: 确认消息
            default: 默认值
            
        Returns:
            用户是否确认
        """
        if not sys.stdin.isatty():
            # 非交互模式，使用默认值
            return default
        
        default_str = "Y/n" if default else "y/N"
        response = input(f"\n❓ {message} ({default_str}): ").strip().lower()
        
        if not response:
            return default
        
        return response in ('y', 'yes', '是')
    
    def classify_files(self, source_dir: str, rules: Dict[str, List[str]], 
                       target_dir: Optional[str] = None, 
                       overwrite: bool = False,
                       confirm: bool = False) -> Dict:
        """
        根据规则分类文件
        
        Args:
            source_dir: 源目录路径
            rules: 分类规则，键为目录名，值为后缀列表
            target_dir: 目标目录路径，如果为None则使用源目录
            overwrite: 是否覆盖已存在的文件
            confirm: 是否需要用户确认
            
        Returns:
            操作统计信息
            
        Raises:
            DirectoryNotFoundError: 源目录不存在
            InvalidArgumentError: 路径不是目录或分类规则为空
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(path=source_dir)
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(
                message=f"路径不是目录: {source_dir}",
                suggestion="请提供有效的目录路径"
            )
        
        # 检查分类规则
        if not rules:
            raise InvalidArgumentError(
                message="分类规则为空",
                suggestion="请检查config.ini文件或使用--rules参数指定规则"
            )
        
        # 设置目标目录
        if target_dir is None:
            target_dir = source_dir
        
        # 规范化路径
        source_dir = os.path.normpath(os.path.abspath(source_dir))
        target_dir = os.path.normpath(os.path.abspath(target_dir))
        
        # 收集所有分类目录（用于跳过）
        category_dirs = [os.path.join(target_dir, cat) for cat in rules.keys()]
        
        # 统计文件总数
        total_files = self._count_files(source_dir, recursive=True, skip_dirs=category_dirs)
        
        # 幂等检查
        if self.idempotent_manager:
            idempotent_summary = self.idempotent_manager.get_state_summary()
            if idempotent_summary.get('total_processed', 0) > 0:
                self.logger.info(
                    f"幂等控制: 发现 {idempotent_summary['total_processed']} 条已处理记录，将跳过已处理的文件"
                )
        
        self.logger.info("=" * 60)
        self.logger.info(f"开始分类文件")
        self.logger.info(f"源目录: {source_dir}")
        self.logger.info(f"目标目录: {target_dir}")
        self.logger.info(f"待处理文件数: {total_files}")
        self.logger.info(f"试运行模式: {'是' if self.dry_run else '否'}")
        self.logger.info(f"覆盖模式: {'是' if overwrite else '否'}")
        self.logger.info("=" * 60)
        self.logger.info(f"分类规则: {rules}")
        
        # 用户确认
        if confirm and total_files > 0:
            if not self._get_confirmation(
                f"即将分类 {total_files} 个文件，是否继续？",
                default=True
            ):
                self.logger.info("用户取消操作")
                return self.stats.copy()
        
        # 使用信号处理器
        with SignalHandler(self.logger):
            # 创建进度追踪器
            progress = ProgressTracker(
                total_files, 
                self.logger, 
                self.show_progress,
                description="分类文件"
            )
            
            # 遍历源目录
            for root, dirs, files in os.walk(source_dir):
                # 规范化当前目录路径
                root = os.path.normpath(os.path.abspath(root))
                
                # 跳过分类目录（避免处理已分类的文件）
                should_skip = False
                for cat_dir in category_dirs:
                    if self._is_subdirectory(cat_dir, root) or root == cat_dir:
                        should_skip = True
                        break
                
                if should_skip:
                    self.logger.debug(f"跳过分类目录: {root}")
                    continue
                
                for filename in files:
                    self.stats['processed'] += 1
                    source_path = os.path.join(root, filename)
                    
                    # 幂等检查
                    if self._check_idempotent(source_path, "分类"):
                        self.stats['skipped'] += 1
                        progress.update()
                        continue
                    
                    # 获取文件后缀
                    _, ext = os.path.splitext(filename)
                    ext = ext.lower()
                    
                    # 查找匹配的分类规则
                    matched = False
                    for category, extensions in rules.items():
                        if ext in extensions:
                            # 构建目标路径
                            category_dir = os.path.join(target_dir, category)
                            target_path = os.path.join(category_dir, filename)
                            
                            # 移动文件
                            success, _ = self._move_file(
                                source_path, target_path, overwrite, "分类"
                            )
                            
                            if success:
                                self.stats['success'] += 1
                                # 标记已处理
                                self._mark_processed(source_path, "分类")
                            else:
                                self.stats['failed'] += 1
                            
                            matched = True
                            break
                    
                    if not matched:
                        self.stats['skipped'] += 1
                        self.logger.debug(f"跳过未分类文件: {source_path} (后缀: {ext})")
                    
                    # 更新进度
                    progress.update()
            
            # 完成进度
            progress.finish("分类操作完成")
        
        # 保存幂等状态
        if self.idempotent_manager:
            self.idempotent_manager.save()
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def archive_by_extension(self, source_dir: str, target_dir: Optional[str] = None,
                              extensions: Optional[List[str]] = None,
                              overwrite: bool = False,
                              confirm: bool = False) -> Dict:
        """
        按文件后缀归档
        
        Args:
            source_dir: 源目录路径
            target_dir: 目标目录路径，如果为None则使用源目录
            extensions: 要归档的后缀列表，如果为None则归档所有后缀
            overwrite: 是否覆盖已存在的文件
            confirm: 是否需要用户确认
            
        Returns:
            操作统计信息
            
        Raises:
            DirectoryNotFoundError: 源目录不存在
            InvalidArgumentError: 路径不是目录
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(path=source_dir)
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(
                message=f"路径不是目录: {source_dir}",
                suggestion="请提供有效的目录路径"
            )
        
        # 设置目标目录
        if target_dir is None:
            target_dir = source_dir
        
        # 规范化路径
        source_dir = os.path.normpath(os.path.abspath(source_dir))
        target_dir = os.path.normpath(os.path.abspath(target_dir))
        
        # 处理后缀列表
        if extensions:
            extensions = [ext.lower() if ext.startswith('.') else f'.{ext.lower()}' 
                          for ext in extensions]
        
        # 统计文件总数
        total_files = self._count_files(source_dir, recursive=True)
        
        self.logger.info("=" * 60)
        self.logger.info(f"开始按后缀归档文件")
        self.logger.info(f"源目录: {source_dir}")
        self.logger.info(f"目标目录: {target_dir}")
        self.logger.info(f"待处理文件数: {total_files}")
        self.logger.info(f"试运行模式: {'是' if self.dry_run else '否'}")
        self.logger.info(f"覆盖模式: {'是' if overwrite else '否'}")
        self.logger.info("=" * 60)
        if extensions:
            self.logger.info(f"指定归档后缀: {extensions}")
        
        # 用户确认
        if confirm and total_files > 0:
            if not self._get_confirmation(
                f"即将归档 {total_files} 个文件，是否继续？",
                default=True
            ):
                self.logger.info("用户取消操作")
                return self.stats.copy()
        
        # 使用信号处理器
        with SignalHandler(self.logger):
            # 创建进度追踪器
            progress = ProgressTracker(
                total_files, 
                self.logger, 
                self.show_progress,
                description="归档文件"
            )
            
            # 遍历源目录
            for root, dirs, files in os.walk(source_dir):
                # 规范化当前目录路径
                root = os.path.normpath(os.path.abspath(root))
                
                for filename in files:
                    self.stats['processed'] += 1
                    source_path = os.path.join(root, filename)
                    
                    # 幂等检查
                    if self._check_idempotent(source_path, "归档"):
                        self.stats['skipped'] += 1
                        progress.update()
                        continue
                    
                    # 获取文件后缀
                    _, ext = os.path.splitext(filename)
                    ext = ext.lower()
                    
                    # 检查是否需要归档
                    if extensions and ext not in extensions:
                        self.stats['skipped'] += 1
                        self.logger.debug(f"跳过不匹配后缀的文件: {source_path}")
                        progress.update()
                        continue
                    
                    # 使用后缀名作为目录名（去掉前面的点）
                    ext_dir = ext[1:] if ext.startswith('.') else ext
                    ext_dir = ext_dir if ext_dir else 'no_extension'
                    
                    # 构建目标路径
                    ext_folder = os.path.join(target_dir, ext_dir)
                    target_path = os.path.join(ext_folder, filename)
                    
                    # 检查是否会移动到自身子目录
                    if self._is_subdirectory(source_path, target_path):
                        self.stats['skipped'] += 1
                        self.logger.warning(f"跳过循环移动: {source_path} -> {target_path}")
                        progress.update()
                        continue
                    
                    # 移动文件
                    success, _ = self._move_file(
                        source_path, target_path, overwrite, "归档"
                    )
                    
                    if success:
                        self.stats['success'] += 1
                        # 标记已处理
                        self._mark_processed(source_path, "归档")
                    else:
                        self.stats['failed'] += 1
                    
                    # 更新进度
                    progress.update()
            
            # 完成进度
            progress.finish("归档操作完成")
        
        # 保存幂等状态
        if self.idempotent_manager:
            self.idempotent_manager.save()
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def rename_files(self, source_dir: str, pattern: str, replacement: str,
                     recursive: bool = False, test: bool = False,
                     overwrite: bool = False,
                     confirm: bool = False) -> Dict:
        """
        批量重命名文件
        
        Args:
            source_dir: 源目录路径
            pattern: 要匹配的正则表达式模式
            replacement: 替换字符串
            recursive: 是否递归处理子目录
            test: 是否为测试模式，只显示将要执行的操作
            overwrite: 是否覆盖已存在的文件
            confirm: 是否需要用户确认
            
        Returns:
            操作统计信息
            
        Raises:
            DirectoryNotFoundError: 源目录不存在
            InvalidArgumentError: 路径不是目录或正则表达式错误
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(path=source_dir)
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(
                message=f"路径不是目录: {source_dir}",
                suggestion="请提供有效的目录路径"
            )
        
        # 编译正则表达式
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise InvalidArgumentError(
                message=f"正则表达式错误: {str(e)}",
                suggestion="请检查pattern参数是否正确"
            )
        
        # 规范化路径
        source_dir = os.path.normpath(os.path.abspath(source_dir))
        
        # 统计文件总数
        total_files = self._count_files(source_dir, recursive=recursive)
        
        # 确定是否为试运行模式
        actual_dry_run = self.dry_run or test
        
        self.logger.info("=" * 60)
        self.logger.info(f"开始批量重命名文件")
        self.logger.info(f"源目录: {source_dir}")
        self.logger.info(f"匹配模式: {pattern}")
        self.logger.info(f"替换为: {replacement}")
        self.logger.info(f"递归模式: {'是' if recursive else '否'}")
        self.logger.info(f"待处理文件数: {total_files}")
        self.logger.info(f"试运行模式: {'是' if actual_dry_run else '否'}")
        self.logger.info(f"覆盖模式: {'是' if overwrite else '否'}")
        self.logger.info("=" * 60)
        
        # 用户确认
        if confirm and total_files > 0 and not test:
            if not self._get_confirmation(
                f"即将重命名 {total_files} 个文件，是否继续？",
                default=True
            ):
                self.logger.info("用户取消操作")
                return self.stats.copy()
        
        # 使用信号处理器
        with SignalHandler(self.logger):
            # 创建进度追踪器
            progress = ProgressTracker(
                total_files, 
                self.logger, 
                self.show_progress,
                description="重命名文件"
            )
            
            # 遍历源目录
            for root, dirs, files in os.walk(source_dir):
                # 规范化当前目录路径
                root = os.path.normpath(os.path.abspath(root))
                
                for filename in files:
                    # 检查是否匹配
                    if not regex.search(filename):
                        progress.update()
                        continue
                    
                    self.stats['processed'] += 1
                    source_path = os.path.join(root, filename)
                    
                    # 幂等检查
                    if self._check_idempotent(source_path, "重命名"):
                        self.stats['skipped'] += 1
                        progress.update()
                        continue
                    
                    # 生成新文件名
                    new_filename = regex.sub(replacement, filename)
                    
                    # 如果文件名没有变化，跳过
                    if new_filename == filename:
                        self.stats['skipped'] += 1
                        self.logger.debug(f"文件名无变化，跳过: {source_path}")
                        progress.update()
                        continue
                    
                    target_path = os.path.join(root, new_filename)
                    
                    try:
                        if actual_dry_run:
                            self.logger.log_operation("重命名（试运行）", source_path, target_path, True)
                            self.stats['success'] += 1
                            progress.update()
                            continue
                        
                        # 处理目标文件存在的情况
                        if os.path.exists(target_path):
                            if overwrite:
                                self.logger.warning(f"覆盖已存在的文件: {target_path}")
                                # 删除已存在的文件
                                os.remove(target_path)
                            else:
                                # 生成唯一文件名
                                target_path = self._get_unique_filename(target_path)
                                new_filename = os.path.basename(target_path)
                                self.logger.warning(f"目标文件已存在，重命名为: {target_path}")
                        
                        # 定义带重试的重命名操作
                        def do_rename():
                            os.rename(source_path, target_path)
                            return True
                        
                        # 执行重命名（带重试）
                        success = self.retry_executor.execute(do_rename)
                        
                        if success:
                            self.logger.log_operation("重命名", source_path, target_path, True)
                            self.stats['success'] += 1
                            # 标记已处理（使用新路径）
                            self._mark_processed(target_path, "重命名")
                        else:
                            self.stats['failed'] += 1
                        
                    except PermissionError as e:
                        self.logger.log_operation("重命名", source_path, target_path, False)
                        self.logger.error(f"重命名文件失败: 权限不足。请检查文件权限: {source_path}")
                        self.stats['failed'] += 1
                    except FileNotFoundError as e:
                        self.logger.log_operation("重命名", source_path, target_path, False)
                        self.logger.error(f"重命名文件失败: 源文件不存在或已被移动: {source_path}")
                        self.stats['failed'] += 1
                    except Exception as e:
                        self.logger.log_operation("重命名", source_path, target_path, False)
                        self.logger.error(f"重命名文件失败: {str(e)}")
                        self.stats['failed'] += 1
                    
                    # 更新进度
                    progress.update()
                
                # 如果不是递归模式，只处理顶层目录
                if not recursive:
                    break
            
            # 完成进度
            progress.finish("重命名操作完成")
        
        # 保存幂等状态
        if self.idempotent_manager:
            self.idempotent_manager.save()
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def delete_empty_files(self, source_dir: str, recursive: bool = False,
                            dry_run: bool = None,
                            confirm: bool = False) -> Dict:
        """
        批量删除空文件
        
        Args:
            source_dir: 源目录路径
            recursive: 是否递归处理子目录
            dry_run: 是否为试运行模式，覆盖实例的dry_run设置
            confirm: 是否需要用户确认
            
        Returns:
            操作统计信息
            
        Raises:
            DirectoryNotFoundError: 源目录不存在
            InvalidArgumentError: 路径不是目录
        """
        self._reset_stats()
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(path=source_dir)
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(
                message=f"路径不是目录: {source_dir}",
                suggestion="请提供有效的目录路径"
            )
        
        # 规范化路径
        source_dir = os.path.normpath(os.path.abspath(source_dir))
        
        # 确定实际的试运行模式
        actual_dry_run = dry_run if dry_run is not None else self.dry_run
        
        # 统计文件总数
        total_files = self._count_files(source_dir, recursive=recursive)
        
        self.logger.info("=" * 60)
        self.logger.info(f"开始删除空文件")
        self.logger.info(f"源目录: {source_dir}")
        self.logger.info(f"递归模式: {'是' if recursive else '否'}")
        self.logger.info(f"待检查文件数: {total_files}")
        self.logger.info(f"试运行模式: {'是' if actual_dry_run else '否'}")
        self.logger.info("=" * 60)
        
        # 使用信号处理器
        with SignalHandler(self.logger):
            # 创建进度追踪器
            progress = ProgressTracker(
                total_files, 
                self.logger, 
                self.show_progress,
                description="删除空文件"
            )
            
            # 遍历源目录
            for root, dirs, files in os.walk(source_dir):
                # 规范化当前目录路径
                root = os.path.normpath(os.path.abspath(root))
                
                for filename in files:
                    self.stats['processed'] += 1
                    file_path = os.path.join(root, filename)
                    
                    # 幂等检查
                    if self._check_idempotent(file_path, "删除空文件"):
                        self.stats['skipped'] += 1
                        progress.update()
                        continue
                    
                    try:
                        # 检查文件是否存在（可能被其他进程删除）
                        if not os.path.exists(file_path):
                            self.stats['skipped'] += 1
                            self.logger.debug(f"文件不存在，跳过: {file_path}")
                            progress.update()
                            continue
                        
                        # 检查文件大小
                        try:
                            file_size = os.path.getsize(file_path)
                        except OSError as e:
                            self.stats['skipped'] += 1
                            self.logger.warning(f"无法获取文件大小，跳过: {file_path}。错误: {str(e)}")
                            progress.update()
                            continue
                        
                        if file_size == 0:
                            # 需要确认删除
                            if confirm and not actual_dry_run:
                                if not self._get_confirmation(
                                    f"确定要删除空文件: {file_path}？",
                                    default=False
                                ):
                                    self.stats['skipped'] += 1
                                    self.logger.info(f"跳过删除: {file_path}")
                                    progress.update()
                                    continue
                            
                            if actual_dry_run:
                                self.logger.log_operation("删除空文件（试运行）", file_path, None, True)
                                self.stats['success'] += 1
                                progress.update()
                                continue
                            
                            # 定义带重试的删除操作
                            def do_delete():
                                os.remove(file_path)
                                return True
                            
                            # 执行删除（带重试）
                            try:
                                success = self.retry_executor.execute(do_delete)
                                
                                if success:
                                    self.logger.log_operation("删除空文件", file_path, None, True)
                                    self.stats['success'] += 1
                                    # 标记已处理
                                    self._mark_processed(file_path, "删除空文件")
                                else:
                                    self.stats['failed'] += 1
                                    
                            except PermissionError as e:
                                self.logger.log_operation("删除空文件", file_path, None, False)
                                self.logger.error(f"删除空文件失败: 权限不足。请检查文件权限: {file_path}")
                                self.stats['failed'] += 1
                            except OSError as e:
                                self.logger.log_operation("删除空文件", file_path, None, False)
                                self.logger.error(f"删除空文件失败: {str(e)}")
                                self.stats['failed'] += 1
                        else:
                            self.stats['skipped'] += 1
                            self.logger.debug(f"跳过非空文件: {file_path} (大小: {file_size}字节)")
                            
                    except Exception as e:
                        self.logger.log_operation("删除空文件", file_path, None, False)
                        self.logger.error(f"处理文件时发生错误: {file_path}。错误: {str(e)}")
                        self.stats['failed'] += 1
                    
                    # 更新进度
                    progress.update()
                
                # 如果不是递归模式，只处理顶层目录
                if not recursive:
                    break
            
            # 完成进度
            progress.finish("删除空文件操作完成")
        
        # 保存幂等状态
        if self.idempotent_manager:
            self.idempotent_manager.save()
        
        self.logger.log_statistics(self.stats)
        return self.stats.copy()
    
    def list_directory(self, source_dir: str, recursive: bool = False) -> List[Dict]:
        """
        列出目录中的文件信息
        
        Args:
            source_dir: 源目录路径
            recursive: 是否递归列出子目录
            
        Returns:
            文件信息列表
            
        Raises:
            DirectoryNotFoundError: 源目录不存在
            InvalidArgumentError: 路径不是目录
        """
        files_info = []
        
        # 检查源目录
        if not os.path.exists(source_dir):
            raise DirectoryNotFoundError(path=source_dir)
        
        if not os.path.isdir(source_dir):
            raise InvalidArgumentError(
                message=f"路径不是目录: {source_dir}",
                suggestion="请提供有效的目录路径"
            )
        
        # 规范化路径
        source_dir = os.path.normpath(os.path.abspath(source_dir))
        
        self.logger.info(f"列出目录内容: {source_dir}")
        
        # 统计文件总数
        total_files = self._count_files(source_dir, recursive=recursive)
        self.logger.info(f"共找到 {total_files} 个文件")
        
        # 创建进度追踪器
        progress = ProgressTracker(
            total_files, 
            self.logger, 
            self.show_progress,
            description="扫描文件"
        )
        
        # 遍历源目录
        for root, dirs, files in os.walk(source_dir):
            # 规范化当前目录路径
            root = os.path.normpath(os.path.abspath(root))
            
            for filename in files:
                file_path = os.path.join(root, filename)
                
                try:
                    # 获取文件信息
                    stat_info = os.stat(file_path)
                    file_info = {
                        'name': filename,
                        'path': file_path,
                        'size': stat_info.st_size,
                        'extension': os.path.splitext(filename)[1].lower(),
                        'modified_time': datetime.fromtimestamp(stat_info.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
                    }
                    files_info.append(file_info)
                    
                except Exception as e:
                    self.logger.error(f"获取文件信息失败: {file_path}。错误: {str(e)}")
                
                # 更新进度
                progress.update()
            
            # 如果不是递归模式，只处理顶层目录
            if not recursive:
                break
        
        # 完成进度
        progress.finish("文件扫描完成")
        
        return files_info
