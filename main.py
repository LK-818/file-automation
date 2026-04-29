#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件批量处理工具主程序入口
整合所有模块，提供完整的命令行功能
"""

import sys
import traceback
import os
from typing import Dict, Any, Optional

from file_processor.config import ConfigManager
from file_processor.logger import Logger
from file_processor.processor import FileProcessor
from file_processor.cli import CLI
from file_processor.idempotent import IdempotentManager
from file_processor.retry import RetryStrategy
from file_processor.exceptions import (
    FileProcessorError, ConfigurationError, 
    DirectoryNotFoundError, FileOperationError,
    InvalidArgumentError, PermissionError,
    OperationAbortedError, IdempotentCheckError,
    RetryExhaustedError
)


def load_configuration(args: Dict[str, Any]) -> ConfigManager:
    """
    加载配置文件
    
    Args:
        args: 命令行参数字典
        
    Returns:
        配置管理器实例
    """
    config_path = args.get('config')
    try:
        return ConfigManager(config_path)
    except ConfigurationError as e:
        print(f"\n❌ 配置错误: {e}")
        print("\n💡 提示: 请确保config.ini文件存在且格式正确。")
        sys.exit(1)


def setup_logger(config: ConfigManager, args: Dict[str, Any]) -> Logger:
    """
    设置日志记录器
    
    Args:
        config: 配置管理器实例
        args: 命令行参数字典
        
    Returns:
        日志记录器实例
    """
    # 优先使用命令行参数
    log_level = args.get('log_level') or config.get('DEFAULT', 'log_level', 'INFO')
    log_file = args.get('log_file') or config.get('DEFAULT', 'log_file', None)
    dry_run = args.get('dry_run', False)
    
    return Logger(log_level=log_level, log_file=log_file, dry_run=dry_run)


def setup_idempotent_manager(args: Dict[str, Any], logger: Logger) -> Optional[IdempotentManager]:
    """
    设置幂等管理器
    
    Args:
        args: 命令行参数字典
        logger: 日志记录器
        
    Returns:
        幂等管理器实例（如果启用幂等控制）
    """
    # 检查是否启用幂等控制
    idempotent_enabled = args.get('idempotent', False)
    force_mode = args.get('force', False)
    
    if not idempotent_enabled:
        return None
    
    # 确定幂等状态存储目录
    source_dir = args.get('source')
    idempotent_dir = args.get('idempotent_dir') or source_dir
    
    # 规范化路径
    if idempotent_dir:
        idempotent_dir = os.path.normpath(os.path.abspath(idempotent_dir))
    
    logger.info(f"幂等控制已启用，状态文件存储目录: {idempotent_dir}")
    
    if force_mode:
        logger.warning("⚠️  强制模式已启用，将跳过幂等检查（即使已处理过也会重新处理）")
    
    return IdempotentManager(
        working_dir=idempotent_dir,
        logger=logger,
        enabled=idempotent_enabled,
        force=force_mode
    )


def setup_retry_strategy(args: Dict[str, Any]) -> RetryStrategy:
    """
    设置重试策略
    
    Args:
        args: 命令行参数字典
        
    Returns:
        重试策略实例
    """
    retry_count = args.get('retry_count', 3)
    
    return RetryStrategy(
        max_retries=retry_count,
        initial_delay=1.0,
        backoff_factor=2.0,
        jitter=True
    )


def clear_idempotent_state(args: Dict[str, Any], logger: Logger):
    """
    清除幂等状态
    
    Args:
        args: 命令行参数字典
        logger: 日志记录器
    """
    # 确定幂等状态存储目录
    source_dir = args.get('source')
    idempotent_dir = args.get('idempotent_dir') or source_dir
    
    # 规范化路径
    if idempotent_dir:
        idempotent_dir = os.path.normpath(os.path.abspath(idempotent_dir))
    
    logger.info(f"正在清除幂等状态，目录: {idempotent_dir}")
    
    # 创建临时幂等管理器来清除状态
    idempotent_manager = IdempotentManager(
        working_dir=idempotent_dir,
        logger=logger,
        enabled=True,
        force=False
    )
    
    idempotent_manager.clear_state()
    
    logger.info("✅ 幂等状态已清除")
    print("\n✅ 幂等状态已清除，下次运行将重新处理所有文件")


def execute_command(args: Dict[str, Any], config: ConfigManager, 
                    logger: Logger, processor: FileProcessor,
                    idempotent_manager: Optional[IdempotentManager]) -> Dict:
    """
    执行用户指定的命令
    
    Args:
        args: 命令行参数字典
        config: 配置管理器实例
        logger: 日志记录器实例
        processor: 文件处理器实例
        idempotent_manager: 幂等管理器实例
        
    Returns:
        操作结果统计
    """
    command = args.get('command')
    source_dir = args.get('source')
    target_dir = args.get('target')
    overwrite = args.get('overwrite', False)
    confirm = args.get('confirm', False)
    
    if command == 'classify':
        # 分类命令
        # 优先使用命令行指定的规则
        if 'rules_dict' in args and args['rules_dict']:
            rules = args['rules_dict']
            logger.info(f"使用自定义分类规则: {rules}")
        else:
            # 使用配置文件中的规则
            rules = config.get_classification_rules()
            logger.info(f"使用配置文件中的分类规则")
        
        # 检查规则是否为空
        if not rules:
            raise InvalidArgumentError(
                message="分类规则为空",
                suggestion="请检查config.ini文件或使用--rules参数指定规则"
            )
        
        return processor.classify_files(
            source_dir=source_dir,
            rules=rules,
            target_dir=target_dir,
            overwrite=overwrite,
            confirm=confirm
        )
    
    elif command == 'archive':
        # 归档命令
        extensions = args.get('extensions_list')
        
        return processor.archive_by_extension(
            source_dir=source_dir,
            target_dir=target_dir,
            extensions=extensions,
            overwrite=overwrite,
            confirm=confirm
        )
    
    elif command == 'rename':
        # 重命名命令
        pattern = args.get('pattern')
        replacement = args.get('replacement')
        recursive = args.get('recursive', False)
        test = args.get('test', False)
        
        return processor.rename_files(
            source_dir=source_dir,
            pattern=pattern,
            replacement=replacement,
            recursive=recursive,
            test=test,
            overwrite=overwrite,
            confirm=confirm
        )
    
    elif command == 'delete-empty':
        # 删除空文件命令
        recursive = args.get('recursive', False)
        
        return processor.delete_empty_files(
            source_dir=source_dir,
            recursive=recursive,
            confirm=confirm
        )
    
    elif command == 'list':
        # 列出文件命令
        recursive = args.get('recursive', False)
        output_format = args.get('format', 'table')
        
        files_info = processor.list_directory(
            source_dir=source_dir,
            recursive=recursive
        )
        
        # 格式化输出
        if output_format == 'json':
            import json
            print(json.dumps(files_info, indent=2, ensure_ascii=False))
        elif output_format == 'table':
            print("\n文件列表:")
            print("-" * 80)
            print(f"{'文件名':<30} {'大小(字节)':<12} {'后缀':<10} {'修改时间':<20}")
            print("-" * 80)
            for file_info in files_info:
                print(f"{file_info['name']:<30} {file_info['size']:<12} "
                      f"{file_info['extension']:<10} {file_info['modified_time']:<20}")
            print("-" * 80)
            print(f"总计: {len(files_info)} 个文件")
        else:  # simple
            for file_info in files_info:
                print(f"{file_info['path']} ({file_info['size']} bytes)")
        
        return {'total': len(files_info)}
    
    else:
        raise InvalidArgumentError(
            message=f"未知命令: {command}",
            suggestion="使用 --help 查看可用命令"
        )


def format_exception_for_user(exc: Exception, include_traceback: bool = False) -> str:
    """
    格式化异常信息用于显示给用户
    
    Args:
        exc: 异常实例
        include_traceback: 是否包含堆栈跟踪
        
    Returns:
        格式化的异常信息
    """
    result = []
    
    # 添加异常消息
    result.append(str(exc))
    
    # 如果是自定义异常，添加建议
    if hasattr(exc, 'suggestion') and exc.suggestion:
        result.append(f"\n💡 提示: {exc.suggestion}")
    
    # 如果需要，添加堆栈跟踪（仅在调试模式或用户请求时）
    if include_traceback:
        result.append("\n📋 详细错误信息:")
        result.append(traceback.format_exc())
    
    return ''.join(result)


def main():
    """
    主函数
    """
    cli = CLI()
    
    try:
        # 解析命令行参数
        args = cli.parse_args()
        
        # 如果没有指定命令，显示帮助信息
        if not args.get('command'):
            cli.print_help()
            sys.exit(0)
        
        # 加载配置
        config = load_configuration(args)
        
        # 设置日志
        logger = setup_logger(config, args)
        
        # 检查是否是清除幂等状态命令
        if args.get('command') == 'clear-state':
            clear_idempotent_state(args, logger)
            sys.exit(0)
        
        # 设置幂等管理器
        idempotent_manager = setup_idempotent_manager(args, logger)
        
        # 设置重试策略
        retry_strategy = setup_retry_strategy(args)
        
        # 创建文件处理器
        dry_run = args.get('dry_run', False)
        show_progress = args.get('show_progress', True)
        processor = FileProcessor(
            logger=logger, 
            dry_run=dry_run,
            show_progress=show_progress,
            idempotent_manager=idempotent_manager,
            retry_strategy=retry_strategy
        )
        
        # 记录开始信息
        logger.info("=" * 60)
        logger.info(f"开始执行操作: {args.get('command')}")
        logger.info(f"源目录: {args.get('source')}")
        if args.get('target'):
            logger.info(f"目标目录: {args.get('target')}")
        logger.info(f"试运行模式: {'是' if dry_run else '否'}")
        logger.info(f"显示进度: {'是' if show_progress else '否'}")
        if args.get('overwrite'):
            logger.info(f"覆盖模式: 是")
        if args.get('confirm'):
            logger.info(f"交互确认: 是")
        if args.get('idempotent'):
            logger.info(f"幂等控制: 是")
        if args.get('force'):
            logger.info(f"强制模式: 是")
        logger.info(f"重试次数: {args.get('retry_count', 3)}")
        logger.info("=" * 60)
        
        # 执行命令
        result = execute_command(args, config, logger, processor, idempotent_manager)
        
        # 记录结束信息
        logger.info("=" * 60)
        logger.info("✅ 操作完成")
        if result:
            logger.info(f"📊 处理统计:")
            logger.info(f"   - 处理文件数: {result.get('processed', 0)}")
            logger.info(f"   - 成功: {result.get('success', 0)}")
            logger.info(f"   - 失败: {result.get('failed', 0)}")
            logger.info(f"   - 跳过: {result.get('skipped', 0)}")
            if result.get('idempotent_skipped', 0) > 0:
                logger.info(f"   - 幂等跳过: {result.get('idempotent_skipped', 0)}")
        logger.info("=" * 60)
        
        # 显示友好的完成消息
        print("\n" + "=" * 60)
        print("✅ 操作完成")
        print("=" * 60)
        if result:
            print(f"📊 处理统计:")
            print(f"   - 处理文件数: {result.get('processed', 0)}")
            print(f"   - 成功: {result.get('success', 0)}")
            print(f"   - 失败: {result.get('failed', 0)}")
            print(f"   - 跳过: {result.get('skipped', 0)}")
            if result.get('idempotent_skipped', 0) > 0:
                print(f"   - 幂等跳过: {result.get('idempotent_skipped', 0)}")
        print("=" * 60)
        
        sys.exit(0)
        
    except InvalidArgumentError as e:
        print(f"\n❌ 参数错误: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(2)
        
    except DirectoryNotFoundError as e:
        print(f"\n❌ 目录不存在: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(3)
        
    except PermissionError as e:
        print(f"\n❌ 权限不足: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(4)
        
    except FileOperationError as e:
        print(f"\n❌ 文件操作失败: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(5)
        
    except ConfigurationError as e:
        print(f"\n❌ 配置错误: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(6)
        
    except IdempotentCheckError as e:
        print(f"\n❌ 幂等检查错误: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(8)
        
    except RetryExhaustedError as e:
        print(f"\n❌ 重试失败: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(9)
        
    except OperationAbortedError as e:
        print(f"\n⚠️ 操作已中止: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(10)
        
    except FileProcessorError as e:
        print(f"\n❌ 处理错误: {e}")
        if hasattr(e, 'suggestion') and e.suggestion:
            print(f"\n💡 提示: {e.suggestion}")
        sys.exit(7)
        
    except KeyboardInterrupt:
        print("\n\n⚠️ 操作被用户中断")
        print("\n💡 提示: 已处理的文件状态已保存，下次运行将跳过已处理的文件（如果启用了幂等控制）")
        sys.exit(130)
        
    except Exception as e:
        # 捕获未预期的异常 - 隐藏敏感堆栈，但记录到日志
        print(f"\n❌ 发生未预期的错误: {str(e)}")
        print("\n💡 提示: 请查看日志文件获取详细信息，或使用 -v 参数获取更多输出")
        
        # 记录完整的堆栈到日志
        try:
            # 尝试获取logger
            config = ConfigManager()
            logger = setup_logger(config, {})
            logger.critical(f"未预期的错误: {str(e)}")
            logger.critical(traceback.format_exc())
        except Exception:
            # 如果无法创建logger，至少打印到控制台（在调试模式下）
            pass
        
        sys.exit(99)


if __name__ == "__main__":
    main()
