import pandas as pd
import numpy as np
from typing import Dict, List, Any
import logging
import time
from .data_connector import VetDataConnector
from utils.api_utils import log_performance_metric

class VetAnalyzer:

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.data_connector = VetDataConnector()
        
        # Performance tracking
        self.processing_stats = {
            'total_analyses': 0,
            'total_records_processed': 0,
            'total_processing_time': 0,
            'data_quality_scores': []
        }
    
    def process_raw_data(self, raw_data: List[Dict]) -> pd.DataFrame:
        processing_start_time = time.time()
        self.processing_stats['total_analyses'] += 1
        
        self.logger.info(f"Analysis #{self.processing_stats['total_analyses']}: Processing {len(raw_data)} raw vet records")
        
        conversion_start = time.time()
        df = self.data_connector.convert_to_dataframe(raw_data)
        conversion_time = time.time() - conversion_start
        
        if not df.empty:
            self.processing_stats['total_records_processed'] += len(df)
            
            self.logger.info(f"Processed DataFrame has {len(df)} rows and {len(df.columns)} columns")
            source_counts = df['source'].value_counts().to_dict()
            self.logger.info(f"Data sources distribution: {source_counts}")
            
            # Calculate data completeness metrics
            completeness_metrics = {}
            key_fields = ['name', 'rating', 'phone', 'address', 'latitude', 'longitude']
            
            for field in key_fields:
                if field in df.columns:
                    non_empty = df[field].notna().sum()
                    completeness_metrics[field] = (non_empty / len(df)) * 100
                else:
                    completeness_metrics[field] = 0
            
            avg_completeness = sum(completeness_metrics.values()) / len(completeness_metrics)
            self.processing_stats['data_quality_scores'].append(avg_completeness)
            
            if 'rating' in df.columns:
                avg_rating = df['rating'].mean()
                rating_null = df['rating'].isna().sum()
                rating_completeness = ((len(df) - rating_null) / len(df)) * 100
                self.logger.info(f"Average rating: {avg_rating:.2f}, Rating completeness: {rating_completeness:.1f}%")
            
            # Analyze review data if available
            review_stats = self._analyze_review_coverage(df)
            
        else:
            self.logger.warning("Processed DataFrame is empty")
            avg_completeness = 0
            review_stats = {}
        
        total_processing_time = time.time() - processing_start_time
        self.processing_stats['total_processing_time'] += total_processing_time
        
        # Log comprehensive processing metrics
        log_performance_metric(
            metric_type="data_analysis",
            value=total_processing_time,
            context="raw_data_processing",
            details={
                'analysis_number': self.processing_stats['total_analyses'],
                'input_records': len(raw_data),
                'output_records': len(df),
                'conversion_time': conversion_time,
                'data_quality_score': avg_completeness,
                'completeness_metrics': completeness_metrics,
                'source_distribution': source_counts if not df.empty else {},
                'review_stats': review_stats,
                'cumulative_records_processed': self.processing_stats['total_records_processed']
            }
        )
        
        self.logger.info(f"Data analysis completed in {total_processing_time:.2f}s with {avg_completeness:.1f}% data quality score")
        return df
    
    def _analyze_review_coverage(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Analyze review data coverage and quality"""
        if 'reviews' not in df.columns:
            return {'reviews_available': False}
        
        vets_with_reviews = df[df['reviews'].apply(lambda x: len(x) > 0 if isinstance(x, list) else False)].shape[0]
        total_reviews = sum(len(reviews) if isinstance(reviews, list) else 0 for reviews in df['reviews'])
        
        review_coverage = (vets_with_reviews / len(df)) * 100 if len(df) > 0 else 0
        avg_reviews_per_vet = total_reviews / len(df) if len(df) > 0 else 0
        
        return {
            'reviews_available': True,
            'vets_with_reviews': vets_with_reviews,
            'total_reviews': total_reviews,
            'review_coverage_percentage': review_coverage,
            'avg_reviews_per_vet': avg_reviews_per_vet
        }
    
    def calculate_composite_score(self, df: pd.DataFrame) -> pd.DataFrame:
        scoring_start_time = time.time()
        self.logger.info("Calculating composite scores")
        
        scored_df = self.data_connector.calculate_composite_score(df)
        scoring_time = time.time() - scoring_start_time
        
        if 'composite_score' in scored_df.columns:
            avg_score = scored_df['composite_score'].mean()
            max_score = scored_df['composite_score'].max()
            min_score = scored_df['composite_score'].min()
            std_score = scored_df['composite_score'].std()
            
            # Score distribution analysis
            score_distribution = {
                'excellent': (scored_df['composite_score'] >= 0.8).sum(),
                'good': ((scored_df['composite_score'] >= 0.6) & (scored_df['composite_score'] < 0.8)).sum(),
                'average': ((scored_df['composite_score'] >= 0.4) & (scored_df['composite_score'] < 0.6)).sum(),
                'poor': (scored_df['composite_score'] < 0.4).sum()
            }
            
            self.logger.info(f"Composite scores - Avg: {avg_score:.3f}, Min: {min_score:.3f}, Max: {max_score:.3f}, Std: {std_score:.3f}")
            
            log_performance_metric(
                metric_type="composite_scoring",
                value=scoring_time,
                context="vet_scoring",
                details={
                    'records_scored': len(scored_df),
                    'avg_score': avg_score,
                    'min_score': min_score,
                    'max_score': max_score,
                    'std_score': std_score,
                    'score_distribution': score_distribution
                }
            )
        else:
            self.logger.warning("No composite scores calculated")
            
            log_performance_metric(
                metric_type="composite_scoring",
                value=scoring_time,
                context="vet_scoring",
                details={
                    'records_scored': 0,
                    'error': 'no_scores_calculated'
                }
            )
        
        return scored_df
    
    def analyze_categories(self, df: pd.DataFrame) -> Dict[str, Any]:
        category_start_time = time.time()
        
        if df.empty or 'categories' not in df.columns:
            return {
                'category_count': 0,
                'analysis_time': time.time() - category_start_time
            }
        
        all_categories = []
        category_coverage = 0
        
        for cat_list in df['categories'].dropna():
            if isinstance(cat_list, list) and cat_list:
                category_coverage += 1
                all_categories.extend([c.lower() if isinstance(c, str) else c for c in cat_list])
        
        from collections import Counter
        category_counts = Counter(all_categories)
        
        top_categories = category_counts.most_common(10)
        
        exotic_count = df['handles_exotic'].sum() if 'handles_exotic' in df.columns else 0
        exotic_percent = (exotic_count / len(df)) * 100 if len(df) > 0 else 0
        
        category_coverage_percent = (category_coverage / len(df)) * 100 if len(df) > 0 else 0
        
        analysis_time = time.time() - category_start_time
        
        result = {
            'category_count': len(category_counts),
            'top_categories': top_categories,
            'exotic_count': exotic_count,
            'exotic_percent': exotic_percent,
            'category_coverage_percent': category_coverage_percent,
            'analysis_time': analysis_time
        }
        
        log_performance_metric(
            metric_type="category_analysis",
            value=analysis_time,
            context="vet_categories",
            details={
                'total_vets': len(df),
                'unique_categories': len(category_counts),
                'vets_with_categories': category_coverage,
                'category_coverage_percent': category_coverage_percent,
                'exotic_coverage_percent': exotic_percent,
                'top_5_categories': top_categories[:5]
            }
        )
        
        return result
    
    def get_data_quality_metrics(self, df: pd.DataFrame) -> Dict[str, Any]:
        quality_start_time = time.time()
        
        if df.empty:
            return {
                'quality_score': 0,
                'completeness': 0,
                'analysis_time': time.time() - quality_start_time
            }
        
        key_fields = ['name', 'rating', 'phone', 'address', 'latitude', 'longitude']
        completeness = {}
        
        for field in key_fields:
            if field in df.columns:
                non_empty = df[field].notna().sum()
                completeness[field] = (non_empty / len(df)) * 100
            else:
                completeness[field] = 0
        
        avg_completeness = sum(completeness.values()) / len(completeness)
        has_reviews = 'reviews' in df.columns
        review_count = 0
        reviews_with_text = 0
        
        if has_reviews:
            for reviews in df['reviews']:
                if isinstance(reviews, list):
                    review_count += len(reviews)
                    reviews_with_text += sum(1 for review in reviews 
                                           if isinstance(review, dict) and review.get('text', '').strip())
        
        # Calculate additional quality metrics
        rating_validity = 0
        if 'rating' in df.columns:
            valid_ratings = df[(df['rating'] >= 0) & (df['rating'] <= 5)].shape[0]
            rating_validity = (valid_ratings / len(df)) * 100
        
        phone_format_validity = 0
        if 'phone' in df.columns:
            # Simple phone validation (contains digits and reasonable length)
            valid_phones = df[df['phone'].str.len().between(10, 15, na=False)].shape[0]
            phone_format_validity = (valid_phones / len(df)) * 100
        
        coordinate_validity = 0
        if 'latitude' in df.columns and 'longitude' in df.columns:
            valid_coords = df[
                (df['latitude'].between(-90, 90, na=False)) & 
                (df['longitude'].between(-180, 180, na=False))
            ].shape[0]
            coordinate_validity = (valid_coords / len(df)) * 100
        
        analysis_time = time.time() - quality_start_time
        
        result = {
            'quality_score': avg_completeness / 100,
            'completeness': completeness,
            'review_count': review_count,
            'avg_reviews_per_vet': review_count / len(df) if len(df) > 0 else 0,
            'reviews_with_text': reviews_with_text,
            'rating_validity_percent': rating_validity,
            'phone_validity_percent': phone_format_validity,
            'coordinate_validity_percent': coordinate_validity,
            'analysis_time': analysis_time
        }
        
        log_performance_metric(
            metric_type="data_quality_analysis",
            value=analysis_time,
            context="quality_assessment",
            details={
                'records_analyzed': len(df),
                'overall_quality_score': avg_completeness,
                'completeness_breakdown': completeness,
                'review_metrics': {
                    'total_reviews': review_count,
                    'avg_per_vet': result['avg_reviews_per_vet'],
                    'reviews_with_text': reviews_with_text
                },
                'validity_metrics': {
                    'rating_validity': rating_validity,
                    'phone_validity': phone_format_validity,
                    'coordinate_validity': coordinate_validity
                }
            }
        )
        
        return result
    
    def get_processing_stats(self) -> Dict[str, Any]:
        """Return comprehensive processing statistics"""
        avg_processing_time = (self.processing_stats['total_processing_time'] / 
                             self.processing_stats['total_analyses'] 
                             if self.processing_stats['total_analyses'] > 0 else 0)
        
        avg_quality_score = (sum(self.processing_stats['data_quality_scores']) / 
                           len(self.processing_stats['data_quality_scores'])
                           if self.processing_stats['data_quality_scores'] else 0)
        
        return {
            'total_analyses_performed': self.processing_stats['total_analyses'],
            'total_records_processed': self.processing_stats['total_records_processed'],
            'average_processing_time': round(avg_processing_time, 3),
            'average_quality_score': round(avg_quality_score, 2),
            'total_processing_time': round(self.processing_stats['total_processing_time'], 2)
        }