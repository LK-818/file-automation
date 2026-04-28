#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件批量处理工具主程序入口
整合所有模块，提供完整的命令行功能
"""

import sys
import traceback
from typing import Dict, Any

from file_processor.config import ConfigManager
from file_processor.logger import Logger
from file_processor.processor import FileProcessor
from file_processor.cli import CLI
from file_processor.exceptions import (
    FileProcessorError, ConfigurationError, 
    DirectoryNotFoundError, FileOperationError,
    InvalidArgumentError, PermissionError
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
        print(f"配置错误: {e}")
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


def execute_command(args: Dict[str, Any], config: ConfigManager, 
                    logger: Logger, processor: FileProcessor) -> Dict:
    """
    执行用户指定的命令
    
    Args:
        args: 命令行参数字典
        config: 配置管理器实例
        logger: 日志记录器实例
        processor: 文件处理器实例
        
    Returns:
        操作结果统计
    """
    command = args.get('command')
    source_dir = args.get('source')
    target_dir = args.get('target')
    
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
        
        return processor.classify_files(
            source_dir=source_dir,
            rules=rules,
            target_dir=target_dir
        )
    
    elif command == 'archive':
        # 归档命令
        extensions = args.get('extensions_list')
        
        return processor.archive_by_extension(
            source_dir=source_dir,
            target_dir=target_dir,
            extensions=extensions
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
            test=test
        )
    
    elif command == 'delete-empty':
        # 删除空文件命令
        recursive = args.get('recursive', False)
        
        return processor.delete_empty_files(
            source_dir=source_dir,
            recursive=recursive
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
        raise InvalidArgumentError(f"未知命令: {command}")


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
        
        # 创建文件处理器
        dry_run = args.get('dry_run', False)
        processor = FileProcessor(logger=logger, dry_run=dry_run)
        
        # 记录开始信息
        logger.info("=" * 60)
        logger.info(f"开始执行操作: {args.get('command')}")
        logger.info(f"源目录: {args.get('source')}")
        if args.get('target'):
            logger.info(f"目标目录: {args.get('target')}")
        logger.info(f"试运行模式: {'是' if dry_run else '否'}")
        logger.info("=" * 60)
        
        # 执行命令
        result = execute_command(args, config, logger, processor)
        
        # 记录结束信息
        logger.info("=" * 60)
        logger.info("操作完成")
        logger.info("=" * 60)
        
        sys.exit(0)
        
    except InvalidArgumentError as e:
        print(f"\n参数错误: {e}")
        print("\n使用 --help 参数查看帮助信息")
        sys.exit(2)
        
    except DirectoryNotFoundError as e:
        print(f"\n目录不存在: {e}")
        sys.exit(3)
        
    except PermissionError as e:
        print(f"\n权限不足: {e}")
        sys.exit(4)
        
    except FileOperationError as e:
        print(f"\n文件操作失败: {e}")
        sys.exit(5)
        
    except ConfigurationError as e:
        print(f"\n配置错误: {e}")
        sys.exit(6)
        
    except FileProcessorError as e:
        print(f"\n处理错误: {e}")
        sys.exit(7)
        
    except KeyboardInterrupt:
        print("\n\n操作被用户中断")
        sys.exit(130)
        
    except Exception as e:
        # 捕获未预期的异常
        print(f"\n发生未预期的错误: {e}")
        print("\n详细错误信息:")
        traceback.print_exc()
        sys.exit(99)


if __name__ == "__main__":
    main()
