#pragma once

#include "subvector.h"

#include <cstddef>
#include <memory>
#include <new>
#include <stdexcept>

class HashTable;

class List {
    struct Node {
        int id;
        int value;
        Node* next;
    };

    Node* head_ = nullptr;

    void move_nodes_to(List* buckets, std::size_t count) noexcept {
        while (head_) {
            Node* node = head_;
            head_ = node->next;
            List& bucket = buckets[static_cast<std::size_t>(node->id) % count];
            node->next = bucket.head_;
            bucket.head_ = node;
        }
    }

    friend class HashTable;

public:
    List() = default;
    List(const List&) = delete;
    List& operator=(const List&) = delete;

    ~List() {
        while (head_) {
            Node* node = head_;
            head_ = node->next;
            delete node;
        }
    }

    bool insert(int id, int value) {
        int previous;
        if (get(id, previous)) return false;
        head_ = new Node{id, value, head_};
        return true;
    }

    template<bool Count = false>
    bool get(int id, int& value, std::size_t* comparisons = nullptr) const {
        for (const Node* node = head_; node; node = node->next) {
            if constexpr (Count) ++*comparisons;
            if (node->id == id) {
                value = node->value;
                return true;
            }
        }
        return false;
    }

    bool erase(int id) {
        Node** link = &head_;
        while (*link) {
            Node* node = *link;
            if (node->id == id) {
                *link = node->next;
                delete node;
                return true;
            }
            link = &node->next;
        }
        return false;
    }

    std::size_t length() const {
        std::size_t size = 0;
        for (const Node* node = head_; node; node = node->next) ++size;
        return size;
    }
};

class HashTable {
    std::size_t count_;
    std::unique_ptr<List[]> buckets_;

    static std::unique_ptr<List[]> make_buckets(std::size_t count) {
        if (count == 0) throw std::invalid_argument("bucket count must be positive");
        return std::make_unique<List[]>(count);
    }

    std::size_t index(int id) const {
        return static_cast<std::size_t>(id) % count_;
    }

public:
    explicit HashTable(std::size_t count) : count_(count), buckets_(make_buckets(count)) {}
    HashTable(const HashTable&) = delete;
    HashTable& operator=(const HashTable&) = delete;

    bool insert(int id, int value) { return buckets_[index(id)].insert(id, value); }

    template<bool Count = false>
    bool get(int id, int& value, std::size_t* comparisons = nullptr) const {
        return buckets_[index(id)].get<Count>(id, value, comparisons);
    }

    bool erase(int id) { return buckets_[index(id)].erase(id); }

    void rehash(std::size_t new_count) {
        if (new_count == count_) return;
        auto fresh = make_buckets(new_count);
        for (std::size_t i = 0; i < count_; ++i) {
            buckets_[i].move_nodes_to(fresh.get(), new_count);
        }
        buckets_ = std::move(fresh);
        count_ = new_count;
    }

    std::size_t bucket_size(std::size_t i) const { return buckets_[i].length(); }
};

class SubvectorStorage {
    subvector records_;

public:
    explicit SubvectorStorage(unsigned count) {
        if (!records_.resize(2 * count)) throw std::bad_alloc();
    }

    void append(int id, int value) {
        if (!records_.push_back(id) || !records_.push_back(value)) throw std::bad_alloc();
    }

    template<bool Count = false>
    bool get(int id, int& value, std::size_t* comparisons = nullptr) const {
        for (unsigned end = records_.get_size(); end != 0; end -= 2) {
            if constexpr (Count) ++*comparisons;
            if (records_.get(end - 2) == id) {
                value = records_.get(end - 1);
                return true;
            }
        }
        return false;
    }
};
