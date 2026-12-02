#ifndef SUBVECTOR_H
#define SUBVECTOR_H

class subvector {
public:
    subvector();
    ~subvector();

    subvector(const subvector&) = delete;
    subvector& operator=(const subvector&) = delete;

    bool push_back(int d) {
        if (size == capacity && !grow()) {
            return false;
        }
        data[size] = d;
        ++size;
        return true;
    }

    int pop_back();
    bool resize(unsigned int new_capacity);
    void shrink_to_fit();
    void clear();

    void set_growth_factor(double factor);
    void set_growth_step(unsigned int step);

    unsigned int get_size() const { return size; }
    unsigned int get_capacity() const { return capacity; }
    int get(unsigned int index) const { return data[index]; }

private:
    bool grow();

    int* data;
    unsigned int size;
    unsigned int capacity;

    bool multiply;
    double factor;
    unsigned int step;
};

#endif
