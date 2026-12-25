#!/usr/bin/env python3
"""
PCVF Performance Benchmarking Script

This script performs comprehensive performance testing on the PetCare Vet Finder application
to generate real metrics for resume inclusion.

Usage:
    python benchmark.py --mode [quick|full] --output [console|file]
"""

import asyncio
import time
import requests
import json
import statistics
import argparse
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import threading
import os
import sys

class PCVFBenchmark:
    def __init__(self, base_url="http://localhost:5000"):
        self.base_url = base_url
        self.results = {
            'timestamp': datetime.now().isoformat(),
            'test_summary': {},
            'response_times': [],
            'api_performance': {},
            'search_accuracy': {},
            'system_performance': {}
        }
        
    def test_api_connectivity(self):
        """Test basic API connectivity and health"""
        print("Testing API connectivity...")
        try:
            response = requests.get(f"{self.base_url}/health", timeout=10)
            if response.status_code == 200:
                print("✓ API is healthy and responsive")
                return True
            else:
                print(f"✗ API returned status {response.status_code}")
                return False
        except Exception as e:
            print(f"✗ API connectivity failed: {e}")
            return False
    
    def benchmark_search_performance(self, test_locations, iterations_per_location=5):
        """Benchmark search endpoint performance"""
        print(f"Benchmarking search performance with {len(test_locations)} locations, {iterations_per_location} iterations each...")
        
        all_response_times = []
        successful_requests = 0
        failed_requests = 0
        cache_hits = 0
        
        search_data_template = {
            'pet_type': 'dog',
            'price': '$$',
            'max_distance': 10,
            'specialties': []
        }
        
        for location in test_locations:
            location_times = []
            print(f"  Testing location: {location}")
            
            for iteration in range(iterations_per_location):
                search_data = search_data_template.copy()
                search_data['location'] = location
                
                start_time = time.time()
                try:
                    response = requests.post(
                        f"{self.base_url}/api/search",
                        json=search_data,
                        headers={'Content-Type': 'application/json'},
                        timeout=30
                    )
                    end_time = time.time()
                    response_time = end_time - start_time
                    
                    if response.status_code == 200:
                        successful_requests += 1
                        location_times.append(response_time)
                        all_response_times.append(response_time)
                        
                        # Check if served from cache
                        result = response.json()
                        if result.get('served_from_cache', False):
                            cache_hits += 1
                            
                        print(f"    Iteration {iteration + 1}: {response_time:.2f}s ({result.get('count', 0)} results)")
                        
                        # Add small delay between requests to avoid overwhelming the system
                        time.sleep(0.5)
                    else:
                        failed_requests += 1
                        print(f"    Iteration {iteration + 1}: FAILED (status {response.status_code})")
                        
                except Exception as e:
                    failed_requests += 1
                    print(f"    Iteration {iteration + 1}: ERROR ({str(e)})")
            
            if location_times:
                avg_location_time = statistics.mean(location_times)
                print(f"  {location} average: {avg_location_time:.2f}s")
        
        # Calculate performance statistics
        if all_response_times:
            self.results['api_performance'] = {
                'total_requests': successful_requests + failed_requests,
                'successful_requests': successful_requests,
                'failed_requests': failed_requests,
                'success_rate_percent': round((successful_requests / (successful_requests + failed_requests)) * 100, 1),
                'cache_hits': cache_hits,
                'cache_hit_rate_percent': round((cache_hits / successful_requests) * 100, 1) if successful_requests > 0 else 0,
                'average_response_time': round(statistics.mean(all_response_times), 2),
                'median_response_time': round(statistics.median(all_response_times), 2),
                'min_response_time': round(min(all_response_times), 2),
                'max_response_time': round(max(all_response_times), 2),
                'p95_response_time': round(sorted(all_response_times)[int(0.95 * len(all_response_times))], 2),
                'std_deviation': round(statistics.stdev(all_response_times), 2) if len(all_response_times) > 1 else 0
            }
            
            print(f"\n📊 Search Performance Results:")
            print(f"   Success Rate: {self.results['api_performance']['success_rate_percent']}%")
            print(f"   Average Response Time: {self.results['api_performance']['average_response_time']}s")
            print(f"   95th Percentile: {self.results['api_performance']['p95_response_time']}s")
            print(f"   Cache Hit Rate: {self.results['api_performance']['cache_hit_rate_percent']}%")
        
        return all_response_times
    
    def benchmark_concurrent_performance(self, location="New York, NY", concurrent_users=5, requests_per_user=3):
        """Benchmark performance under concurrent load"""
        print(f"Testing concurrent performance: {concurrent_users} users, {requests_per_user} requests each...")
        
        concurrent_times = []
        successful_concurrent = 0
        failed_concurrent = 0
        
        def make_concurrent_request(user_id):
            user_times = []
            for req_num in range(requests_per_user):
                start_time = time.time()
                try:
                    response = requests.post(
                        f"{self.base_url}/api/search",
                        json={
                            'location': f"{location}",
                            'pet_type': 'dog',
                            'price': '$$',
                            'max_distance': 10,
                            'specialties': []
                        },
                        headers={'Content-Type': 'application/json'},
                        timeout=30
                    )
                    end_time = time.time()
                    
                    if response.status_code == 200:
                        user_times.append(end_time - start_time)
                        return 'success', user_times
                    else:
                        return 'failed', []
                        
                except Exception as e:
                    return 'error', []
            
            return 'completed', user_times
        
        # Execute concurrent requests
        with ThreadPoolExecutor(max_workers=concurrent_users) as executor:
            futures = [executor.submit(make_concurrent_request, i) for i in range(concurrent_users)]
            
            for future in futures:
                status, times = future.result()
                if status == 'success' or status == 'completed':
                    successful_concurrent += len(times)
                    concurrent_times.extend(times)
                else:
                    failed_concurrent += 1
        
        if concurrent_times:
            concurrent_performance = {
                'concurrent_users': concurrent_users,
                'requests_per_user': requests_per_user,
                'total_requests': len(concurrent_times) + failed_concurrent,
                'successful_requests': len(concurrent_times),
                'avg_concurrent_response_time': round(statistics.mean(concurrent_times), 2),
                'max_concurrent_response_time': round(max(concurrent_times), 2),
                'concurrent_throughput_rps': round(len(concurrent_times) / max(concurrent_times), 1) if concurrent_times else 0
            }
            
            self.results['system_performance']['concurrent_performance'] = concurrent_performance
            
            print(f"   Concurrent Average Response: {concurrent_performance['avg_concurrent_response_time']}s")
            print(f"   Max Response Under Load: {concurrent_performance['max_concurrent_response_time']}s")
            print(f"   Estimated Throughput: {concurrent_performance['concurrent_throughput_rps']} requests/second")
    
    def test_data_accuracy(self, test_locations):
        """Test data retrieval accuracy and completeness"""
        print("Testing data accuracy and completeness...")
        
        accuracy_results = {
            'locations_tested': len(test_locations),
            'successful_retrievals': 0,
            'total_vets_found': 0,
            'avg_results_per_search': 0,
            'data_quality_scores': []
        }
        
        for location in test_locations:
            try:
                response = requests.post(
                    f"{self.base_url}/api/search",
                    json={
                        'location': location,
                        'pet_type': 'dog',
                        'max_distance': 15
                    },
                    headers={'Content-Type': 'application/json'},
                    timeout=30
                )
                
                if response.status_code == 200:
                    result = response.json()
                    count = result.get('count', 0)
                    
                    if count > 0:
                        accuracy_results['successful_retrievals'] += 1
                        accuracy_results['total_vets_found'] += count
                        
                        # Analyze data quality
                        recommendations = result.get('recommendations', [])
                        if recommendations:
                            complete_records = 0
                            for vet in recommendations:
                                completeness_score = 0
                                required_fields = ['name', 'address', 'phone', 'rating']
                                
                                for field in required_fields:
                                    if vet.get(field) and str(vet[field]).strip():
                                        completeness_score += 1
                                
                                if completeness_score >= 3:  # At least 3/4 fields complete
                                    complete_records += 1
                            
                            quality_score = (complete_records / len(recommendations)) * 100
                            accuracy_results['data_quality_scores'].append(quality_score)
                    
                    print(f"  {location}: {count} vets found")
                
            except Exception as e:
                print(f"  {location}: ERROR - {str(e)}")
        
        if accuracy_results['successful_retrievals'] > 0:
            accuracy_results['avg_results_per_search'] = round(
                accuracy_results['total_vets_found'] / accuracy_results['successful_retrievals'], 1
            )
        
        if accuracy_results['data_quality_scores']:
            accuracy_results['avg_data_quality_score'] = round(
                statistics.mean(accuracy_results['data_quality_scores']), 1
            )
        
        self.results['search_accuracy'] = accuracy_results
        
        print(f"\n📈 Data Accuracy Results:")
        print(f"   Successful Retrievals: {accuracy_results['successful_retrievals']}/{accuracy_results['locations_tested']}")
        print(f"   Average Results per Search: {accuracy_results['avg_results_per_search']}")
        print(f"   Data Quality Score: {accuracy_results.get('avg_data_quality_score', 'N/A')}%")
    
    def get_system_metrics(self):
        """Retrieve current system performance metrics"""
        print("Retrieving system metrics...")
        
        try:
            response = requests.get(f"{self.base_url}/api/metrics", timeout=10)
            if response.status_code == 200:
                metrics = response.json()
                self.results['system_performance']['current_metrics'] = metrics
                
                # Display key metrics
                app_metrics = metrics.get('application_metrics', {})
                response_metrics = metrics.get('response_time_metrics', {})
                cache_metrics = metrics.get('cache_metrics', {})
                
                print(f"   Total System Searches: {app_metrics.get('total_searches', 0)}")
                print(f"   System Success Rate: {app_metrics.get('success_rate_percent', 0)}%")
                print(f"   System Cache Hit Rate: {cache_metrics.get('cache_hit_rate_percent', 0)}%")
                
        except Exception as e:
            print(f"   Could not retrieve system metrics: {e}")
    
    def run_benchmark(self, mode='quick'):
        """Run the complete benchmark suite"""
        print(f"🚀 Starting PCVF Performance Benchmark ({mode} mode)")
        print(f"Timestamp: {self.results['timestamp']}")
        print("=" * 60)
        
        # Test locations for different modes
        quick_locations = ["New York, NY", "Los Angeles, CA", "Chicago, IL"]
        full_locations = [
            "New York, NY", "Los Angeles, CA", "Chicago, IL", "Houston, TX",
            "Phoenix, AZ", "Philadelphia, PA", "San Antonio, TX", "San Diego, CA",
            "Dallas, TX", "San Jose, CA"
        ]
        
        test_locations = quick_locations if mode == 'quick' else full_locations
        iterations = 3 if mode == 'quick' else 5
        
        # Step 1: Test connectivity
        if not self.test_api_connectivity():
            print("❌ API connectivity test failed. Cannot proceed with benchmarks.")
            return False
        
        print()
        
        # Step 2: Benchmark search performance
        response_times = self.benchmark_search_performance(test_locations, iterations)
        print()
        
        # Step 3: Test concurrent performance (only in full mode)
        if mode == 'full':
            self.benchmark_concurrent_performance()
            print()
        
        # Step 4: Test data accuracy
        self.test_data_accuracy(test_locations[:3])  # Test with first 3 locations
        print()
        
        # Step 5: Get system metrics
        self.get_system_metrics()
        print()
        
        # Generate summary
        self.generate_summary()
        
        return True
    
    def generate_summary(self):
        """Generate a summary of benchmark results for resume use"""
        print("📋 BENCHMARK SUMMARY FOR RESUME")
        print("=" * 40)
        
        api_perf = self.results.get('api_performance', {})
        search_acc = self.results.get('search_accuracy', {})
        sys_perf = self.results.get('system_performance', {})
        
        resume_metrics = []
        
        if api_perf.get('success_rate_percent'):
            resume_metrics.append(f"Achieved {api_perf['success_rate_percent']}% API success rate")
        
        if api_perf.get('average_response_time'):
            resume_metrics.append(f"Average search response time of {api_perf['average_response_time']}s")
        
        if api_perf.get('cache_hit_rate_percent'):
            resume_metrics.append(f"Cache hit rate of {api_perf['cache_hit_rate_percent']}%")
        
        if search_acc.get('avg_data_quality_score'):
            resume_metrics.append(f"Data quality score of {search_acc['avg_data_quality_score']}%")
        
        if search_acc.get('avg_results_per_search'):
            resume_metrics.append(f"Average {search_acc['avg_results_per_search']} results per search")
        
        concurrent_perf = sys_perf.get('concurrent_performance', {})
        if concurrent_perf.get('concurrent_throughput_rps'):
            resume_metrics.append(f"System throughput of {concurrent_perf['concurrent_throughput_rps']} requests/second")
        
        self.results['resume_metrics'] = resume_metrics
        
        print("RESUME-READY METRICS:")
        for i, metric in enumerate(resume_metrics, 1):
            print(f"{i}. {metric}")
        
        # Additional technical details
        print("\nTECHNICAL PERFORMANCE DETAILS:")
        if api_perf:
            print(f"• P95 Response Time: {api_perf.get('p95_response_time', 'N/A')}s")
            print(f"• Standard Deviation: {api_perf.get('std_deviation', 'N/A')}s")
            print(f"• Total Requests Tested: {api_perf.get('total_requests', 'N/A')}")
        
        if search_acc:
            print(f"• Locations Successfully Tested: {search_acc.get('successful_retrievals', 'N/A')}/{search_acc.get('locations_tested', 'N/A')}")
            print(f"• Total Vets Retrieved: {search_acc.get('total_vets_found', 'N/A')}")
    
    def save_results(self, filename=None):
        """Save benchmark results to file"""
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"benchmark_results_{timestamp}.json"
        
        os.makedirs("data/processed", exist_ok=True)
        filepath = os.path.join("data/processed", filename)
        
        try:
            with open(filepath, 'w') as f:
                json.dump(self.results, f, indent=2, default=str)
            print(f"\n💾 Results saved to: {filepath}")
            return filepath
        except Exception as e:
            print(f"❌ Failed to save results: {e}")
            return None

def main():
    parser = argparse.ArgumentParser(description='PCVF Performance Benchmark Tool')
    parser.add_argument('--mode', choices=['quick', 'full'], default='quick',
                        help='Benchmark mode: quick (3 locations, 3 iterations) or full (10 locations, 5 iterations)')
    parser.add_argument('--output', choices=['console', 'file', 'both'], default='both',
                        help='Output results to console, file, or both')
    parser.add_argument('--url', default='http://localhost:5000',
                        help='Base URL for the PCVF application (default: http://localhost:5000)')
    
    args = parser.parse_args()
    
    # Initialize benchmark
    benchmark = PCVFBenchmark(base_url=args.url)
    
    # Run benchmark
    success = benchmark.run_benchmark(mode=args.mode)
    
    if success:
        if args.output in ['file', 'both']:
            benchmark.save_results()
        
        print(f"\n✅ Benchmark completed successfully!")
        print("\nNext steps:")
        print("1. Copy the resume-ready metrics above")
        print("2. Run this script multiple times to validate consistency")
        print("3. Use different test parameters to generate various metrics")
        
    else:
        print("\n❌ Benchmark failed to complete")
        sys.exit(1)

if __name__ == "__main__":
    main()