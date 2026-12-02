#include "storage.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <random>
#include <string>
#include <unordered_set>
#include <utility>
#include <vector>

using Clock = std::chrono::steady_clock;
using Keys = std::vector<int>;
using Records = std::vector<std::pair<int, int>>;

constexpr unsigned seed = 502026;
constexpr int trials = 7;
constexpr std::size_t series_size = 65536;
constexpr int unchanged = -123456;

void require(bool condition) {
    if (!condition) throw std::runtime_error("a consistency check failed");
}

template<class Storage>
void test_operations(Storage& storage) {
    int value = unchanged;
    require(!storage.get(1, value) && value == unchanged && !storage.erase(1));
    require(storage.insert(1, 10) && storage.insert(5, 50) && storage.insert(9, 90));
    require(!storage.insert(5, 99) && storage.get(5, value) && value == 50);
    for (const auto& [id, comparisons_expected] : Records{{9, 1}, {5, 2}, {1, 3}, {13, 3}}) {
        std::size_t comparisons = 0;
        value = unchanged;
        require(storage.template get<true>(id, value, &comparisons) == (id != 13));
        require(comparisons == static_cast<std::size_t>(comparisons_expected));
        require(value == (id == 13 ? unchanged : id * 10));
    }
    require(storage.erase(5) && !storage.erase(5));
    require(storage.get(9, value) && value == 90 && storage.get(1, value) && value == 10);
    require(storage.erase(9) && storage.erase(1));
    require(!storage.get(1, value) && value == 10);
}

void self_test() {
    List list;
    HashTable table(4);
    test_operations(list);
    test_operations(table);

    int value = unchanged;
    require(table.insert(1, 10) && table.insert(5, 50) && table.insert(9, 90));
    require(table.bucket_size(1) == 3);
    std::size_t comparisons = 0;
    require(!table.get<true>(2, value, &comparisons) && comparisons == 0 && value == unchanged);
    for (std::size_t count : {8, 8, 1}) {
        table.rehash(count);
        require(table.get(1, value) && value == 10 && table.get(5, value) && value == 50);
        require(table.get(9, value) && value == 90 && !table.get(13, value) && value == 90);
        if (count == 8) require(table.bucket_size(1) == 2 && table.bucket_size(5) == 1);
    }
    bool invalid = false;
    try {
        table.rehash(0);
    } catch (const std::invalid_argument&) {
        invalid = true;
    }
    require(invalid && table.get(9, value) && value == 90);
    require(table.erase(5) && table.erase(9) && table.erase(1));

    SubvectorStorage array(3);
    array.append(1, -10);
    array.append(5, 50);
    array.append(9, 90);
    comparisons = 0;
    require(array.get<true>(1, value, &comparisons) && value == -10 && comparisons == 3);
    require(!array.get(2, value) && value == -10);
}

struct Digest {
    std::size_t found = 0;
    std::int64_t sum = 0;

    bool operator==(const Digest& other) const { return found == other.found && sum == other.sum; }
};

template<bool Count, class Storage>
Digest search(const Storage& storage, const Keys& queries, std::size_t count,
              std::size_t* comparisons = nullptr) {
    Digest digest;
    for (std::size_t i = 0; i < count; ++i) {
        int value;
        if (storage.template get<Count>(queries[i], value, comparisons)) {
            ++digest.found;
            digest.sum += value;
        }
    }
    return digest;
}

struct Timing {
    double ns;
    Digest digest;
};

double elapsed(Clock::time_point start, Clock::time_point stop) {
    return std::chrono::duration<double, std::nano>(stop - start).count();
}

template<class Storage>
Timing measure(const Storage& storage, const Keys& queries, std::size_t count) {
    const auto start = Clock::now();
    const auto digest = search<false>(storage, queries, count);
    const auto stop = Clock::now();
    return {elapsed(start, stop), digest};
}

void insert_records(HashTable& table, const Records& records) {
    for (const auto& [id, value] : records) require(table.insert(id, value));
}

void verify_records(const HashTable& table, const Records& records) {
    for (const auto& [id, value] : records) {
        int actual;
        require(table.get(id, actual) && actual == value);
    }
}

struct Series {
    std::string name;
    Keys queries;
    Digest expected;
};

Keys repeat_and_shuffle(const Keys& keys, std::mt19937& random) {
    require(series_size % keys.size() == 0);
    Keys result;
    result.reserve(series_size);
    while (result.size() < series_size) result.insert(result.end(), keys.begin(), keys.end());
    std::shuffle(result.begin(), result.end(), random);
    return result;
}

Series hits(const Keys& keys, const Records& records, std::mt19937& random) {
    Series result{"hit", repeat_and_shuffle(keys, random), {series_size, 0}};
    for (const auto& record : records) result.expected.sum += record.second;
    result.expected.sum *= static_cast<std::int64_t>(series_size / keys.size());
    return result;
}

void benchmark_search(std::ostream& out, const std::string& experiment, const std::string& dataset,
                      std::size_t m, const Records& records, const std::vector<Series>& series) {
    List list;
    HashTable table(m);
    SubvectorStorage array(static_cast<unsigned>(records.size()));

    for (const auto& [id, value] : records) {
        require(list.insert(id, value) && table.insert(id, value));
        array.append(id, value);
    }

    std::size_t nonempty = 0;
    std::size_t max_chain = 0;
    for (std::size_t i = 0; i < m; ++i) {
        const std::size_t length = table.bucket_size(i);
        nonempty += length != 0;
        max_chain = std::max(max_chain, length);
    }

    for (const Series& batch : series) {
        const Keys& queries = batch.queries;
        const std::array names{"list", "hash", "subvector"};
        std::array<std::size_t, 3> comparisons{};
        require(search<true>(list, queries, queries.size(), &comparisons[0]) == batch.expected);
        require(search<true>(table, queries, queries.size(), &comparisons[1]) == batch.expected);
        require(search<true>(array, queries, queries.size(), &comparisons[2]) == batch.expected);
        require(comparisons[0] == comparisons[2]);

        for (int trial = 0; trial < trials; ++trial) {
            for (int position = 0; position < 3; ++position) {
                const int base = (trial / 2 + position) % 3;
                const int index = trial % 2 == 0 ? base : 2 - base;
                Timing time{};
                switch (index) {
                    case 0: time = measure(list, queries, queries.size()); break;
                    case 1: time = measure(table, queries, queries.size()); break;
                    case 2: time = measure(array, queries, queries.size()); break;
                }
                require(time.digest == batch.expected);
                out << experiment << ',' << dataset << ',' << batch.name << ',' << names[index]
                    << ',' << records.size() << ',' << m << ',' << double(records.size()) / m
                    << ',' << queries.size() << ',' << trial + 1 << ',' << position + 1
                    << ',' << time.ns << ',' << time.ns / queries.size()
                    << ',' << comparisons[index] << ',' << double(comparisons[index]) / queries.size()
                    << ',' << nonempty << ',' << max_chain << ',' << m * sizeof(List)
                    << ',' << time.digest.found << ',' << time.digest.sum << ',' << seed << '\n';
            }
        }
        std::cout << dataset << " M=" << m << ' ' << batch.name << " found=" << batch.expected.found
                  << " sum=" << batch.expected.sum << std::endl;
    }
}

void distribution_experiment(std::ostream& out) {
    constexpr int n = 1024;
    Keys order(n);
    std::iota(order.begin(), order.end(), 0);
    auto insert_random = std::mt19937(seed);
    std::shuffle(order.begin(), order.end(), insert_random);

    for (int scale : {1, n}) {
        auto query_random = std::mt19937(seed + 1);
        Records records;
        for (int i : order) records.emplace_back(i * scale, i - n / 2);
        Keys present, absent, empty;
        for (int i = 0; i < n; ++i) {
            present.push_back(i * scale);
            absent.push_back(i * scale + n * n);
            empty.push_back(i * scale + 1);
        }
        std::vector<Series> series;
        series.push_back(hits(present, records, query_random));
        series.push_back({"miss_same_bucket", repeat_and_shuffle(absent, query_random), {}});
        if (scale == n) series.push_back({"miss_empty_bucket", repeat_and_shuffle(empty, query_random), {}});
        benchmark_search(out, "distribution", scale == 1 ? "spread" : "collision", n, records, series);
    }
}

struct RandomData {
    Records records;
    std::vector<Series> series;
};

RandomData generate_random_data() {
    constexpr int n = 4096;
    auto random = std::mt19937(seed + 2);
    std::uniform_int_distribution<int> key(0, 999999);
    std::unordered_set<int> used;
    Keys present, absent;
    RandomData data;
    while (present.size() < n) {
        const int id = key(random);
        if (used.insert(id).second) {
            data.records.emplace_back(id, static_cast<int>(present.size()) - n / 2);
            present.push_back(id);
        }
    }
    while (absent.size() < n) {
        const int id = key(random);
        if (used.insert(id).second) absent.push_back(id);
    }
    data.series.push_back(hits(present, data.records, random));
    data.series.push_back({"miss", repeat_and_shuffle(absent, random), {}});
    return data;
}

void save_random_data(const RandomData& data) {
    std::ofstream records("data/random_records.csv"), queries("data/random_queries.csv");
    records.exceptions(std::ios::failbit | std::ios::badbit);
    queries.exceptions(std::ios::failbit | std::ios::badbit);
    records << "id,value\n";
    for (const auto& [id, value] : data.records) records << id << ',' << value << '\n';
    queries << "hit_id,miss_id\n";
    for (std::size_t i = 0; i < series_size; ++i) {
        queries << data.series[0].queries[i] << ',' << data.series[1].queries[i] << '\n';
    }
}

void rehash_experiment(std::ostream& out, const RandomData& data) {
    constexpr std::size_t old_m = 256;
    constexpr std::size_t new_m = 4096;
    Keys mixed;
    std::vector<Digest> prefixes(1);
    const auto& hit = data.series[0].queries;
    const auto& miss = data.series[1].queries;
    auto random = std::mt19937(seed + 3);
    HashTable reference(new_m);
    insert_records(reference, data.records);
    for (std::size_t i = 0; i < hit.size(); ++i) {
        std::array pair{hit[i], miss[i]};
        if (random() % 2 != 0) std::swap(pair[0], pair[1]);
        mixed.insert(mixed.end(), pair.begin(), pair.end());
        for (int id : pair) {
            Digest digest = prefixes.back();
            int value;
            if (reference.get(id, value)) {
                ++digest.found;
                digest.sum += value;
            }
            prefixes.push_back(digest);
        }
    }

    for (std::size_t q : {16, 32, 64, 128, 256, 512, 768, 1024, 1536, 2048, 4096, 8192, 16384}) {
        for (int trial = 0; trial < trials; ++trial) {
            HashTable first(old_m), second(old_m);
            insert_records(first, data.records);
            insert_records(second, data.records);
            Timing old_time{}, new_time{};
            double rebuild_ns = 0;
            auto rebuilt_scenario = [&] {
                const auto start = Clock::now();
                second.rehash(new_m);
                const auto stop = Clock::now();
                rebuild_ns = elapsed(start, stop);
                new_time = measure(second, mixed, q);
            };
            if (trial % 2 == 0) {
                old_time = measure(first, mixed, q);
                rebuilt_scenario();
            } else {
                rebuilt_scenario();
                old_time = measure(first, mixed, q);
            }

            require(old_time.digest == prefixes[q] && new_time.digest == prefixes[q]);
            verify_records(second, data.records);
            out << data.records.size() << ',' << old_m << ',' << new_m << ',' << q << ',' << trial + 1
                << ',' << (trial % 2 == 0 ? "old" : "rehash") << ',' << old_time.ns << ','
                << rebuild_ns << ',' << new_time.ns << ',' << rebuild_ns + new_time.ns << ','
                << old_time.digest.found << ',' << old_time.digest.sum << ',' << seed << '\n';
        }
    }
}

int main(int argc, char** argv) {
    self_test();
    std::cout << "Self-test: OK, sizeof(List)=" << sizeof(List) << " bytes\n";
    if (argc == 2 && std::string(argv[1]) == "--test") return 0;

    std::ofstream search_csv("data/search_runs.csv"), rehash_csv("data/rehash_runs.csv");
    search_csv.exceptions(std::ios::failbit | std::ios::badbit);
    rehash_csv.exceptions(std::ios::failbit | std::ios::badbit);
    search_csv << std::setprecision(12)
        << "experiment,dataset,query,structure,n,m,alpha,queries,trial,order,batch_ns,ns_per_query,"
           "comparisons,mean_comparisons,nonempty_buckets,max_chain,bucket_array_bytes,found,checksum,seed\n";
    rehash_csv << std::setprecision(12)
        << "n,old_m,new_m,q,trial,first_scenario,old_search_ns,rehash_ns,new_search_ns,new_total_ns,"
           "found,checksum,seed\n";

    distribution_experiment(search_csv);
    const auto data = generate_random_data();
    save_random_data(data);
    for (std::size_t m : {64, 256, 1024, 4096, 8192}) {
        benchmark_search(search_csv, "bucket_count", "random", m, data.records, data.series);
    }
    rehash_experiment(rehash_csv, data);
    std::cout << "All search checksums and rehash checks: OK\n";
}
