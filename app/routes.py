from flask import Blueprint, render_template, request, jsonify, current_app
from datetime import datetime
import os
import logging
import json
import time
from api.api_manager import APIManager
from analysis.analyzer import VetAnalyzer
from analysis.recommender import VetRecommender
from app.models import SearchResult
from app import cache
from utils.api_utils import log_performance_metric

main = Blueprint('main', __name__)
logger = logging.getLogger(__name__)
api_manager = None
analyzer = None
recommender = None

# Global performance tracking
search_metrics = {
    'total_searches': 0,
    'successful_searches': 0,
    'average_response_times': [],
    'error_count': 0,
    'cache_hits': 0,
    'cache_misses': 0
}

def init_components():
    global api_manager, analyzer, recommender
    if api_manager is None:
        api_manager = APIManager(
            foursquare_api_key=current_app.config.get('FOURSQUARE_API_KEY'),
            tomtom_api_key=current_app.config.get('TOMTOM_API_KEY'),
            here_api_key=current_app.config.get('HERE_API_KEY'),
            yelp_dataset_path=current_app.config.get('YELP_DATASET_PATH'),
            enable_yelp_dataset=current_app.config.get('ENABLE_YELP_DATASET', False)
        )
        
    if analyzer is None:
        analyzer = VetAnalyzer()
        
    if recommender is None:
        recommender = VetRecommender()

@main.route('/')
def index():
    return render_template('index.html')

@main.route('/api/search', methods=['POST'])
def search_vets():
    search_start_time = time.time()
    init_components()
    
    search_metrics['total_searches'] += 1
    current_search_id = search_metrics['total_searches']
    
    data = request.json
    location = data.get('location', '')
    pet_type = data.get('pet_type')
    price_preference = data.get('price')
    max_distance = data.get('max_distance')
    specialties = data.get('specialties', [])
    
    logger.info(f"Search #{current_search_id}: location={location}, pet_type={pet_type}, specialties={specialties}")
    
    user_lat = data.get('latitude')
    user_lng = data.get('longitude')
    user_location = (user_lat, user_lng) if user_lat and user_lng else None
    
    # Check cache first
    cache_key = f"search_{hash(f'{location}_{pet_type}_{price_preference}_{max_distance}_{str(sorted(specialties))}')}'"
    cached_result = cache.get(cache_key)
    
    if cached_result:
        search_metrics['cache_hits'] += 1
        cache_response_time = time.time() - search_start_time
        search_metrics['average_response_times'].append(cache_response_time)
        
        logger.info(f"Search #{current_search_id} served from cache in {cache_response_time:.2f}s")
        
        log_performance_metric(
            metric_type="search_request",
            value=cache_response_time,
            context=location,
            details={
                'search_id': current_search_id,
                'served_from_cache': True,
                'pet_type': pet_type,
                'specialties': specialties
            }
        )
        
        cached_result['served_from_cache'] = True
        cached_result['response_time'] = round(cache_response_time, 2)
        return jsonify(cached_result)
    else:
        search_metrics['cache_misses'] += 1
    
    try:    
        # Data retrieval phase
        data_retrieval_start = time.time()
        all_data = api_manager.get_combined_data(
            location=location,
            max_results_per_source=15,
            pet_type=pet_type,
            specialties=specialties
        )
        data_retrieval_time = time.time() - data_retrieval_start
        
        logger.info(f"Search #{current_search_id}: Retrieved data from {len(api_manager.enabled_apis)} sources with {len(all_data)} total results in {data_retrieval_time:.2f}s")
        
        if not all_data:
            search_error_time = time.time() - search_start_time
            search_metrics['error_count'] += 1
            
            return jsonify({
                'recommendations': [],
                'count': 0,
                'query': {
                    'location': location,
                    'pet_type': pet_type,
                    'price': price_preference,
                    'specialties': specialties
                },
                'data_sources': api_manager.enabled_apis,
                'timestamp': datetime.now().isoformat(),
                'message': "No veterinarians found matching your criteria. Try a different location or broaden your search.",
                'response_time': round(search_error_time, 2),
                'served_from_cache': False
            })
        
        # Data processing phase
        processing_start = time.time()
        processed_df = analyzer.process_raw_data(all_data)
        processing_time = time.time() - processing_start
        
        # Recommendation generation phase
        recommendation_start = time.time()
        recommendations_df = recommender.recommend(
            df=processed_df,
            user_location=user_location,
            pet_type=pet_type,
            price_preference=price_preference,
            max_distance=max_distance,
            specialties=specialties
        )
        recommendation_time = time.time() - recommendation_start
        
        # Result formatting phase
        formatting_start = time.time()
        result_records = recommender.get_recommendation_details(recommendations_df)
        formatting_time = time.time() - formatting_start
        
        total_search_time = time.time() - search_start_time
        search_metrics['average_response_times'].append(total_search_time)
        search_metrics['successful_searches'] += 1
        
        response = {
            'recommendations': result_records if result_records else [],
            'count': len(result_records),
            'query': {
                'location': location,
                'pet_type': pet_type,
                'price': price_preference,
                'specialties': specialties
            },
            'data_sources': api_manager.enabled_apis,
            'timestamp': datetime.now().isoformat(),
            'response_time': round(total_search_time, 2),
            'served_from_cache': False,
            'performance_breakdown': {
                'data_retrieval_time': round(data_retrieval_time, 2),
                'processing_time': round(processing_time, 2),
                'recommendation_time': round(recommendation_time, 2),
                'formatting_time': round(formatting_time, 2)
            }
        }

        if result_records:
            logger.info(f"Search #{current_search_id} completed successfully in {total_search_time:.2f}s: {len(result_records)} recommendations")
            logger.info(f"First recommendation: {result_records[0]['name']} in {result_records[0].get('address', 'Unknown location')}")
        else:
            logger.info(f"Search #{current_search_id} completed in {total_search_time:.2f}s: No recommendations found for {location}")
        
        # Cache successful results
        cache.set(cache_key, response, timeout=300)  # Cache for 5 minutes
        
        # Log comprehensive search metrics
        log_performance_metric(
            metric_type="search_request",
            value=total_search_time,
            context=location,
            details={
                'search_id': current_search_id,
                'served_from_cache': False,
                'pet_type': pet_type,
                'specialties': specialties,
                'results_found': len(result_records),
                'data_sources_used': len(api_manager.enabled_apis),
                'raw_data_count': len(all_data),
                'performance_breakdown': response['performance_breakdown']
            }
        )
        
        if current_app.config.get('SAVE_SEARCH_RESULTS', False):
            filename = f"search_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            filepath = os.path.join(current_app.config['PROCESSED_DATA_DIR'], filename)    
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(response, f, default=str)
            
            logger.info(f"Saved search results to {filepath}")
            
        response_obj = jsonify(response)
        response_obj.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response_obj.headers['Pragma'] = 'no-cache'
        response_obj.headers['Expires'] = '0'
        
        return response_obj
        
    except Exception as e:
        error_time = time.time() - search_start_time
        search_metrics['error_count'] += 1
        search_metrics['average_response_times'].append(error_time)
        
        logger.error(f"Search #{current_search_id} failed after {error_time:.2f}s: {str(e)}", exc_info=True)
        
        log_performance_metric(
            metric_type="search_request",
            value=error_time,
            context=location,
            details={
                'search_id': current_search_id,
                'served_from_cache': False,
                'error': str(e),
                'pet_type': pet_type,
                'specialties': specialties,
                'success': False
            }
        )
        
        return jsonify({
            'error': 'An error occurred while processing your request',
            'message': str(e),
            'count': 0,
            'recommendations': [],
            'response_time': round(error_time, 2),
            'served_from_cache': False
        }), 500

@main.route('/api/metrics')
def get_metrics():
    """Return comprehensive application metrics"""
    init_components()
    
    # Calculate response time statistics
    avg_response_time = (sum(search_metrics['average_response_times']) / 
                        len(search_metrics['average_response_times']) 
                        if search_metrics['average_response_times'] else 0)
    
    median_response_time = 0
    p95_response_time = 0
    if search_metrics['average_response_times']:
        sorted_times = sorted(search_metrics['average_response_times'])
        median_response_time = sorted_times[len(sorted_times) // 2]
        p95_index = int(0.95 * len(sorted_times))
        p95_response_time = sorted_times[p95_index] if p95_index < len(sorted_times) else sorted_times[-1]
    
    # Calculate cache metrics
    total_requests = search_metrics['cache_hits'] + search_metrics['cache_misses']
    cache_hit_rate = (search_metrics['cache_hits'] / total_requests * 100) if total_requests > 0 else 0
    
    # Calculate success rate
    success_rate = (search_metrics['successful_searches'] / search_metrics['total_searches'] * 100) if search_metrics['total_searches'] > 0 else 0
    
    # Get component-specific metrics
    api_manager_stats = api_manager.get_performance_stats() if api_manager else {}
    analyzer_stats = analyzer.get_processing_stats() if analyzer else {}
    
    return jsonify({
        'application_metrics': {
            'total_searches': search_metrics['total_searches'],
            'successful_searches': search_metrics['successful_searches'],
            'error_count': search_metrics['error_count'],
            'success_rate_percent': round(success_rate, 1)
        },
        'response_time_metrics': {
            'average_response_time': round(avg_response_time, 2),
            'median_response_time': round(median_response_time, 2),
            'p95_response_time': round(p95_response_time, 2),
            'total_requests_timed': len(search_metrics['average_response_times'])
        },
        'cache_metrics': {
            'cache_hits': search_metrics['cache_hits'],
            'cache_misses': search_metrics['cache_misses'],
            'cache_hit_rate_percent': round(cache_hit_rate, 1),
            'total_cache_requests': total_requests
        },
        'api_manager_metrics': api_manager_stats,
        'data_analysis_metrics': analyzer_stats,
        'data_sources': {
            'enabled_apis': api_manager.enabled_apis if api_manager else [],
            'total_enabled': len(api_manager.enabled_apis) if api_manager else 0
        },
        'timestamp': datetime.now().isoformat()
    })

@main.route('/api/performance-report')
def get_performance_report():
    """Generate a comprehensive performance report"""
    init_components()
    
    # Read performance metrics from log file
    performance_data = []
    log_file_path = "data/processed/performance_metrics.json"
    
    if os.path.exists(log_file_path):
        try:
            with open(log_file_path, 'r') as f:
                for line in f:
                    try:
                        performance_data.append(json.loads(line.strip()))
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            logger.error(f"Error reading performance log: {e}")
    
    # Analyze performance data
    api_request_times = [d['value'] for d in performance_data if d['metric_type'] == 'api_request_success']
    search_times = [d['value'] for d in performance_data if d['metric_type'] == 'complete_search']
    deduplication_stats = [d['details'] for d in performance_data if d['metric_type'] == 'data_deduplication']
    
    report = {
        'report_generated': datetime.now().isoformat(),
        'data_points_analyzed': len(performance_data),
        'api_performance': {
            'total_api_requests': len(api_request_times),
            'avg_api_response_time': round(sum(api_request_times) / len(api_request_times), 3) if api_request_times else 0,
            'fastest_api_response': round(min(api_request_times), 3) if api_request_times else 0,
            'slowest_api_response': round(max(api_request_times), 3) if api_request_times else 0
        },
        'search_performance': {
            'total_searches_logged': len(search_times),
            'avg_search_time': round(sum(search_times) / len(search_times), 3) if search_times else 0,
            'fastest_search': round(min(search_times), 3) if search_times else 0,
            'slowest_search': round(max(search_times), 3) if search_times else 0
        },
        'deduplication_effectiveness': {}
    }
    
    if deduplication_stats:
        total_original = sum(stat.get('original_count', 0) for stat in deduplication_stats)
        total_final = sum(stat.get('final_count', 0) for stat in deduplication_stats)
        total_removed = total_original - total_final
        
        report['deduplication_effectiveness'] = {
            'total_records_processed': total_original,
            'total_duplicates_removed': total_removed,
            'overall_reduction_rate': round((total_removed / total_original * 100), 1) if total_original > 0 else 0,
            'deduplication_operations': len(deduplication_stats)
        }
    
    return jsonify(report)

@main.route('/api/pet-specialties')
def get_specialties():
    specialties = [
        {"id": "general", "name": "General Practice", "category": "services"},
        {"id": "emergency", "name": "Emergency & Critical Care", "category": "services"},
        {"id": "surgery", "name": "Surgery", "category": "services"},
        {"id": "dental", "name": "Dental", "category": "services"},
        {"id": "dermatology", "name": "Dermatology", "category": "services"},
        {"id": "exotic", "name": "Exotic Animals", "category": "pet_type"},
        {"id": "birds", "name": "Birds", "category": "pet_type"},
        {"id": "reptiles", "name": "Reptiles", "category": "pet_type"},
        {"id": "small_mammals", "name": "Small Mammals", "category": "pet_type"}
    ]
    return jsonify(specialties)

@main.route('/api/filter-categories')
def get_filter_categories():
    categories = [
        {
            "id": "services",
            "name": "Services",
            "description": "Type of veterinary services offered"
        },
        {
            "id": "pet_type",
            "name": "Pet Types",
            "description": "Types of animals treated"
        }
    ]
    return jsonify(categories)

@main.route('/api/data-sources')
def get_data_sources():
    init_components()
    return jsonify({
        'enabled_sources': api_manager.enabled_apis if api_manager else []
    })

@main.route('/api/clear-cache', methods=['POST'])
def clear_cache():
    cache.clear()
    return jsonify({'status': 'Cache cleared'})

@main.route('/api/reset-metrics', methods=['POST'])
def reset_metrics():
    """Reset all performance metrics (for testing purposes)"""
    global search_metrics
    search_metrics = {
        'total_searches': 0,
        'successful_searches': 0,
        'average_response_times': [],
        'error_count': 0,
        'cache_hits': 0,
        'cache_misses': 0
    }
    
    # Clear performance log file
    log_file_path = "data/processed/performance_metrics.json"
    if os.path.exists(log_file_path):
        os.remove(log_file_path)
    
    return jsonify({'status': 'Metrics reset successfully'})